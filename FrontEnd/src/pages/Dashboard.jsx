import React, { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../api'
import TopBar from '../components/TopBar'
import { useAuth } from '../context/useAuth'
import { useToast } from '../context/useToast'

const STATUS_OPTIONS = ['Open', 'In Progress', 'Closed']
const PRIORITY_OPTIONS = ['Low', 'Medium', 'High']
const PAGE_SIZE = 6

const statusClass = (status) => `badge-${status.toLowerCase().replace(/\s+/g, '-')}`
const priorityClass = (priority) => `priority-${priority.toLowerCase()}`
const isOverdue = (issue) => issue.due_date && issue.status !== 'Closed' && issue.due_date < new Date().toISOString().slice(0, 10)

const Dashboard = () => {
  const { isAdmin } = useAuth()
  const { showToast } = useToast()

  const [issues, setIssues] = useState([])
  const [page, setPage] = useState(0)
  const [loadingIssues, setLoadingIssues] = useState(false)

  const [formData, setFormData] = useState({
    title: '',
    description: '',
    status: 'Open',
    priority: 'Medium',
    due_date: '',
    labels: '',
    assignee: '',
  })
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  // Search / filter / sort controls
  const [searchTerm, setSearchTerm] = useState('')
  const [statusFilter, setStatusFilter] = useState('All')
  const [labelFilter, setLabelFilter] = useState('All')
  const [sortBy, setSortBy] = useState('newest')

  // Loads every issue (limit 0 means no limit), so that search, filters and
  // sorting cover all of them. Paging then happens here in the browser.
  const fetchIssues = async () => {
    setLoadingIssues(true)
    try {
      const response = await api.get('/auth/', { params: { limit: 0 } })
      setIssues(response.data.items)
    } catch (error) {
      console.error('Error fetching issues:', error.response?.data || error.message)
    } finally {
      setLoadingIssues(false)
    }
  }

  useEffect(() => {
    fetchIssues()
  }, [])

  const handleInputChange = (event) => {
    setFormData({ ...formData, [event.target.name]: event.target.value })
  }

  const handleNewIssueSubmit = async (event) => {
    event.preventDefault()
    setFormError('')
    setSubmitting(true)

    const payload = {
      ...formData,
      due_date: formData.due_date || null,
      assignee: formData.assignee.trim() || null,
      labels: formData.labels
        .split(',')
        .map((label) => label.trim())
        .filter(Boolean),
    }

    try {
      await api.post('/auth/createIssue', payload)
      setFormData({ title: '', description: '', status: 'Open', priority: 'Medium', due_date: '', labels: '', assignee: '' })
      showToast('Issue created', 'success')
      setPage(0)
      await fetchIssues()
    } catch (error) {
      console.error('Error creating issue:', error.response?.data || error.message)
      setFormError('Could not create the issue. Please check the fields and try again.')
    } finally {
      setSubmitting(false)
    }
  }

  // Optimistic update: flip the status in the UI immediately, then confirm
  // with the server. If the request fails, roll back to the previous value.
  const handleStatusChange = async (id, newStatus) => {
    const previous = issues
    setIssues((prev) => prev.map((issue) => (issue.id === id ? { ...issue, status: newStatus } : issue)))

    try {
      await api.patch(`/auth/${id}`, { status: newStatus })
    } catch (error) {
      console.error('Error updating status:', error.response?.data || error.message)
      setIssues(previous)
      showToast('Could not update status', 'error')
    }
  }

  const handleDelete = async (id) => {
    if (!window.confirm('Delete this issue? This cannot be undone.')) return
    try {
      await api.delete(`/auth/${id}`)
      showToast('Issue deleted', 'success')
      await fetchIssues()
    } catch (error) {
      console.error('Error deleting issue:', error.response?.data || error.message)
      if (error.response?.status === 403) {
        showToast(error.response.data.detail || 'This issue is protected.', 'error')
      } else {
        showToast('Could not delete issue', 'error')
      }
    }
  }

  const allLabels = useMemo(() => {
    const labelSet = new Set()
    issues.forEach((issue) => (issue.labels || []).forEach((label) => labelSet.add(label)))
    return Array.from(labelSet).sort()
  }, [issues])

  const visibleIssues = useMemo(() => {
    let result = issues

    if (statusFilter !== 'All') {
      result = result.filter((issue) => issue.status === statusFilter)
    }

    if (labelFilter !== 'All') {
      result = result.filter((issue) => (issue.labels || []).includes(labelFilter))
    }

    if (searchTerm.trim()) {
      const term = searchTerm.trim().toLowerCase()
      result = result.filter(
        (issue) =>
          issue.title.toLowerCase().includes(term) ||
          (issue.description || '').toLowerCase().includes(term)
      )
    }

    // The API sends newest first. Reversing that, instead of comparing dates,
    // also gets issues made on the same day in the right order.
    if (sortBy === 'newest') return result
    if (sortBy === 'oldest') return [...result].reverse()

    const priorityRank = { High: 3, Medium: 2, Low: 1 }
    result = [...result].sort((a, b) => {
      if (sortBy === 'priority') return (priorityRank[b.priority] || 0) - (priorityRank[a.priority] || 0)
      if (sortBy === 'due_date') return (a.due_date || '9999-99-99').localeCompare(b.due_date || '9999-99-99')
      return 0
    })

    return result
  }, [issues, searchTerm, statusFilter, labelFilter, sortBy])

  const totalPages = Math.max(1, Math.ceil(visibleIssues.length / PAGE_SIZE))
  // Deleting or filtering can leave fewer pages than the one we were on.
  const currentPage = Math.min(page, totalPages - 1)
  const pageIssues = visibleIssues.slice(currentPage * PAGE_SIZE, (currentPage + 1) * PAGE_SIZE)

  // Changing the search, a filter or the sort starts again from page 1.
  const changeAndGoToFirstPage = (setter) => (event) => {
    setter(event.target.value)
    setPage(0)
  }

  return (
    <div className="page">
      <TopBar />

      <div className="container">
        {/* Create Issue */}
        <section className="panel">
          <h2>New Issue</h2>
          <form className="new-issue-form" onSubmit={handleNewIssueSubmit}>
            <div className="field field-title">
              <label htmlFor="title">Title</label>
              <input
                id="title"
                type="text"
                className="input"
                placeholder="Issue title"
                name="title"
                value={formData.title}
                onChange={handleInputChange}
                required
              />
            </div>

            <div className="field field-desc">
              <label htmlFor="description">Description</label>
              <input
                id="description"
                type="text"
                className="input"
                placeholder="Describe the issue"
                name="description"
                value={formData.description}
                onChange={handleInputChange}
                required
              />
            </div>

            <div className="field field-status">
              <label htmlFor="status">Status</label>
              <select id="status" className="input" name="status" value={formData.status} onChange={handleInputChange}>
                {STATUS_OPTIONS.map((option) => (
                  <option key={option} value={option}>{option}</option>
                ))}
              </select>
            </div>

            <div className="field field-status">
              <label htmlFor="priority">Priority</label>
              <select id="priority" className="input" name="priority" value={formData.priority} onChange={handleInputChange}>
                {PRIORITY_OPTIONS.map((option) => (
                  <option key={option} value={option}>{option}</option>
                ))}
              </select>
            </div>

            <div className="field field-status">
              <label htmlFor="due_date">Due date</label>
              <input
                id="due_date"
                type="date"
                className="input"
                name="due_date"
                value={formData.due_date}
                onChange={handleInputChange}
              />
            </div>

            <div className="field field-status">
              <label htmlFor="assignee">Assignee</label>
              <input
                id="assignee"
                type="text"
                className="input"
                placeholder="Unassigned"
                name="assignee"
                value={formData.assignee}
                onChange={handleInputChange}
              />
            </div>

            <div className="field field-desc">
              <label htmlFor="labels">Labels</label>
              <input
                id="labels"
                type="text"
                className="input"
                placeholder="bug, backend (comma separated)"
                name="labels"
                value={formData.labels}
                onChange={handleInputChange}
              />
            </div>

            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Adding…' : 'Add Issue'}
            </button>
          </form>
          {formError && <div className="alert alert-danger">{formError}</div>}
        </section>

        {/* Controls */}
        <section className="controls-bar">
          <input
            type="text"
            className="input search-input"
            placeholder="Search issues…"
            value={searchTerm}
            onChange={changeAndGoToFirstPage(setSearchTerm)}
          />

          <select className="input" value={statusFilter} onChange={changeAndGoToFirstPage(setStatusFilter)}>
            <option value="All">All statuses</option>
            {STATUS_OPTIONS.map((option) => (
              <option key={option} value={option}>{option}</option>
            ))}
          </select>

          <select className="input" value={labelFilter} onChange={changeAndGoToFirstPage(setLabelFilter)}>
            <option value="All">All labels</option>
            {allLabels.map((label) => (
              <option key={label} value={label}>{label}</option>
            ))}
          </select>

          <select className="input" value={sortBy} onChange={changeAndGoToFirstPage(setSortBy)}>
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="priority">By priority</option>
            <option value="due_date">By due date</option>
          </select>
        </section>

        <div className="list-header">
          <h2>Issues ({visibleIssues.length})</h2>
          <button className="btn btn-outline btn-sm" onClick={fetchIssues} disabled={loadingIssues}>
            {loadingIssues ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>

        {visibleIssues.length === 0 ? (
          <div className="empty-state">
            {loadingIssues
              ? 'Loading issues…'
              : issues.length === 0
                ? 'No issues yet. Create one above.'
                : 'No issues match your search/filter.'}
          </div>
        ) : (
          <div className="issue-list">
            {pageIssues.map((issue) => (
              <div className={`issue-card ${issue.is_protected ? 'issue-card-protected' : ''}`} key={issue.id}>
                <div className="issue-main">
                  {issue.is_protected && (
                    <div style={{ marginBottom: '0.4rem' }}>
                      <span className="protected-tag">🔒 Admin Only</span>
                    </div>
                  )}
                  <Link to={`/issues/${issue.id}`} className="issue-title-link">
                    <p className="issue-title">{issue.title}</p>
                  </Link>
                  <p className="issue-desc">{issue.description || 'No description'}</p>
                  <div className="issue-tags">
                    {issue.assignee && <span className="assignee-tag">👤 {issue.assignee}</span>}
                    <span className={`priority-tag ${priorityClass(issue.priority || 'Medium')}`}>
                      {issue.priority || 'Medium'} priority
                    </span>
                    {issue.due_date && (
                      <span className={`due-tag ${isOverdue(issue) ? 'due-overdue' : ''}`}>
                        {isOverdue(issue) ? 'Overdue: ' : 'Due '}{issue.due_date}
                      </span>
                    )}
                    {(issue.labels || []).map((label) => (
                      <span className="label-tag" key={label}>{label}</span>
                    ))}
                  </div>
                </div>

                <div className="issue-side">
                  <select
                    className={`badge-select ${statusClass(issue.status)}`}
                    value={issue.status}
                    onChange={(e) => handleStatusChange(issue.id, e.target.value)}
                  >
                    {STATUS_OPTIONS.map((option) => (
                      <option key={option} value={option}>{option}</option>
                    ))}
                  </select>

                  <div className="issue-actions">
                    <Link to={`/issues/${issue.id}`} className="btn btn-outline btn-sm">
                      View
                    </Link>
                    <button
                      className="btn btn-danger btn-sm"
                      onClick={() => handleDelete(issue.id)}
                      disabled={issue.is_protected && !isAdmin}
                      title={issue.is_protected && !isAdmin ? 'Protected — only an admin can delete this' : undefined}
                    >
                      Delete
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {totalPages > 1 && (
          <div className="pagination">
            <button
              className="btn btn-outline btn-sm"
              onClick={() => setPage(currentPage - 1)}
              disabled={currentPage === 0}
            >
              ← Previous
            </button>
            <span className="hint" style={{ margin: 0 }}>
              Page {currentPage + 1} of {totalPages}
            </span>
            <button
              className="btn btn-outline btn-sm"
              onClick={() => setPage(currentPage + 1)}
              disabled={currentPage + 1 >= totalPages}
            >
              Next →
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

export default Dashboard
