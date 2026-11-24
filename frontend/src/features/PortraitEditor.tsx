import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { managementAPI } from '../api/management'
import { request } from '../api/client'
import { Panel } from '../components/ui'
import type { Player } from '../types'

export function PortraitEditor({player}: {player: Player}) {
  const cache = useQueryClient()
  const fileInput = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [url, setUrl] = useState(player.portrait_path ?? '')
  const [source, setSource] = useState(player.portrait_source ?? '')
  const [license, setLicense] = useState(player.portrait_license ?? '')
  const mutation = useMutation({mutationFn: async (clear: boolean) => {
    if (file && !clear && file.size > 5 * 1024 * 1024) throw new Error('Portraits must be at most five megabytes.')
    if (file && !clear) return managementAPI.uploadPortrait(player.id, file, source, license)
    return request<Player>(`/players/${player.id}`, {method: 'PATCH', body: JSON.stringify({portrait_path: clear ? null : url || null, portrait_source: clear ? null : source || null, portrait_license: clear ? null : license || null})})
  }, onSuccess: async updated => {setFile(null); setUrl(updated.portrait_path ?? ''); setSource(updated.portrait_source ?? ''); setLicense(updated.portrait_license ?? ''); if (fileInput.current) fileInput.current.value = ''; await cache.invalidateQueries()}})
  return <Panel title="Approved character portrait" label="ARTWORK REFERENCE & ATTRIBUTION"><form className="management-body" onSubmit={event => {event.preventDefault(); mutation.mutate(false)}}><div className="form-grid"><label>Upload PNG, JPEG or WebP (up to 5 MB)<input type="file" ref={fileInput} accept="image/png,image/jpeg,image/webp" onChange={event => setFile(event.target.files?.[0] ?? null)}/></label><label>Or approved image URL / local reference<input maxLength={500} value={url} onChange={event => setUrl(event.target.value)} disabled={!!file}/></label><label>Source / attribution<input required={!!file || !!url} maxLength={300} value={source} onChange={event => setSource(event.target.value)}/></label><label>License / permission<input required={!!file || !!url} maxLength={300} value={license} onChange={event => setLicense(event.target.value)}/></label></div><div className="management-actions"><button className="button primary" disabled={mutation.isPending}>Save approved portrait</button><button className="button subtle" type="button" disabled={mutation.isPending} onClick={() => mutation.mutate(true)}>Use placeholder</button></div>{mutation.error && <p role="alert" className="form-error">{mutation.error.message}</p>}</form></Panel>
}
