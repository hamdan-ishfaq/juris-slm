import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { formatDate } from '../lib/utils.jsx'
import { ErrorState, PageHeader, Skeleton } from '../ui'
import { ROLE_NAMES } from '../ui/AppShell'

const ROLES = ['member', 'matter_lead', 'org_admin']
const MATTER_ROLES = { viewer: 'Can read', editor: 'Can add files', owner: 'Owner' }

export default function AdminView({ currentUser }) {
  const [users, setUsers] = useState([])
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState('')
  const [memberEmail, setMemberEmail] = useState('')
  const [memberRole, setMemberRole] = useState('viewer')
  const [matterId, setMatterId] = useState('')
  const [matters, setMatters] = useState([])
  const [org, setOrg] = useState(null)
  const [pending, setPending] = useState(false)
  const [done, setDone] = useState('')

  const load = async (quiet) => {
    if (!quiet) setLoading(true)
    setFailed('')
    try {
      const requests = [api('/api/v1/admin/users'), api('/api/v1/matters')]
      if (currentUser?.role === 'owner' || currentUser?.role === 'org_admin') {
        requests.push(api('/api/v1/admin/org'))
      }
      const results = await Promise.all(requests)
      setUsers(results[0])
      setMatters(results[1])
      if (results[2]) setOrg(results[2])
    } catch (e) {
      setFailed(e.message || 'The users could not be read.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  const change = async (message, action) => {
    setPending(true)
    setDone('')
    try {
      await action()
      setDone(message)
      await load(true)
    } catch {
      /* toast shown by the api handler */
    } finally {
      setPending(false)
    }
  }

  const updateRole = (userId, role) =>
    change('Role changed.', () => api(`/api/v1/admin/users/${userId}/role`, { method: 'PUT', body: JSON.stringify({ role }) }))

  const inviteMember = () => {
    if (!matterId || !memberEmail) return
    change(`${memberEmail} added to the matter.`, async () => {
      await api(`/api/v1/matters/${matterId}/members`, { method: 'POST', body: JSON.stringify({ email: memberEmail, role: memberRole }) })
      setMemberEmail('')
    })
  }

  return (
    <>
      <PageHeader title="Administration" lead={org ? `People in ${org.name}, their roles, and who can open which matter.` : 'People, their roles, and who can open which matter.'} />
      {loading && <Skeleton label="Loading users" />}
      {!loading && failed && <ErrorState message={failed} onRetry={() => load()} />}
      {done && <p className="alert" role="status">{done}</p>}
      {!loading && !failed && (
        <>
          <div className="card list-card">
            <h3>Users</h3>
            <table className="table">
              <thead><tr><th>Email</th><th>Role</th><th>Joined</th><th>Sessions</th></tr></thead>
              <tbody>
                {users.map((u) => {
                  const editable = currentUser?.role === 'owner' && u.id !== currentUser.id && u.role !== 'owner'
                  return (
                    <tr key={u.id}>
                      <td>{u.email}</td>
                      <td data-label="Role">
                        {editable ? (
                          <select aria-label={`Role of ${u.email}`} disabled={pending} value={u.role} onChange={(e) => updateRole(u.id, e.target.value)}>
                            {ROLES.map((r) => <option key={r} value={r}>{ROLE_NAMES[r]}</option>)}
                          </select>
                        ) : ROLE_NAMES[u.role] || u.role}
                      </td>
                      <td data-label="Joined">{formatDate(u.created_at)}</td>
                      <td>
                        {editable && (
                          <button type="button" className="btn btn-ghost btn-sm btn-danger" disabled={pending} onClick={() => change(`${u.email} was signed out everywhere.`, () => api(`/api/v1/admin/users/${u.id}/revoke-sessions`, { method: 'POST' }))}>
                            Sign out everywhere
                          </button>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <div className="card">
            <h3>Add someone to a matter</h3>
            <div className="row">
              <select aria-label="Matter" value={matterId} onChange={(e) => setMatterId(e.target.value)}>
                <option value="">Select matter…</option>
                {matters.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
              </select>
              <input type="email" aria-label="Their email" placeholder="Their email" value={memberEmail} onChange={(e) => setMemberEmail(e.target.value)} />
              <select aria-label="What they may do" value={memberRole} onChange={(e) => setMemberRole(e.target.value)}>
                {Object.entries(MATTER_ROLES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <button type="button" className="btn btn-primary" disabled={pending || !matterId || !memberEmail} onClick={inviteMember}>Invite</button>
            </div>
          </div>
        </>
      )}
    </>
  )
}
