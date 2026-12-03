import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { managementAPI } from '../api/management'
import { request } from '../api/client'
import { findCommonsPortraits } from '../api/portraits'
import { Panel } from '../components/ui'
import type { Player } from '../types'

export function PortraitEditor({player}: {player: Player}) {
  const cache = useQueryClient()
  const fileInput = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [url, setUrl] = useState(player.portrait_path ?? '')
  const [source, setSource] = useState(player.portrait_source ?? '')
  const [license, setLicense] = useState(player.portrait_license ?? '')
  const [searchTerm, setSearchTerm] = useState(player.name)
  const search = useMutation({mutationFn: findCommonsPortraits})
  const [selectedImage, setSelectedImage] = useState<string>()
  const mutation = useMutation({mutationFn: async (clear: boolean) => {
    if (selectedImage && selectedImage === url && !file && !clear) {
      const response = await fetch(selectedImage, {credentials: 'omit', redirect: 'error', signal: AbortSignal.timeout(15000)})
      if (!response.ok) throw new Error('Could not download the portrait from Wikimedia Commons.')
      const image = await response.blob()
      const extensions: Record<string, string> = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}
      const extension = extensions[image.type]
      if (!extension || image.size > 5 * 1024 * 1024) throw new Error('Choose a PNG, JPEG, or WebP portrait under 5 MB.')
      return managementAPI.uploadPortrait(player.id, new File([image], `commons-portrait.${extension}`, {type: image.type}), source, license)
    }
    if (file && !clear && file.size > 5 * 1024 * 1024) throw new Error('Portraits must be at most five megabytes.')
    if (file && !clear) return managementAPI.uploadPortrait(player.id, file, source, license)
    return request<Player>(`/players/${player.id}`, {method: 'PATCH', body: JSON.stringify({portrait_path: clear ? null : url || null, portrait_source: clear ? null : source || null, portrait_license: clear ? null : license || null})})
  }, onSuccess: async updated => {setSelectedImage(undefined); setFile(null); setUrl(updated.portrait_path ?? ''); setSource(updated.portrait_source ?? ''); setLicense(updated.portrait_license ?? ''); if (fileInput.current) fileInput.current.value = ''; await cache.invalidateQueries()}})
  return <Panel title="Approved character portrait" label="ARTWORK REFERENCE & ATTRIBUTION">
    <div className="management-body">
      <form onSubmit={event => {event.preventDefault(); if (searchTerm.trim() && !search.isPending) search.mutate(searchTerm.trim())}}>
        <div className="management-form">
          <label>Wikimedia Commons search<input value={searchTerm} maxLength={200} onChange={event => setSearchTerm(event.target.value)}/></label>
          <button className="button subtle" disabled={!searchTerm.trim() || search.isPending}>{search.isPending ? 'Searching…' : 'Find portraits'}</button>
          <a className="text-link" href={`https://www.google.com/search?tbm=isch&q=${encodeURIComponent(searchTerm.trim() || player.name)}`} target="_blank" rel="noreferrer">Browse Google Images</a>
        </div>
      </form>
      {search.error && <p className="form-error" role="alert">{search.error.message}</p>}
      {search.isSuccess && search.data.length === 0 && <p role="status">No portraits with supported license information were found. Try a different search or browse the original sources.</p>}
      {!!search.data?.length && <div className="prospects-grid" aria-label="Portrait search results">
        {search.data.map(result => <article className="prospect-card" key={result.id}>
          <img src={result.image} alt={result.title} loading="lazy" referrerPolicy="no-referrer" style={{height: 128, width: '100%', objectFit: 'contain'}}/>
          <h3>{result.title}</h3>
          <p>{result.artist} · {result.licenseUrl ? <a className="text-link" href={result.licenseUrl} target="_blank" rel="noreferrer">{result.license}</a> : result.license}</p>
          <div className="management-actions">
            <a className="text-link" href={result.source} target="_blank" rel="noreferrer">View source</a>
            <button className="button subtle" type="button" disabled={mutation.isPending} onClick={() => {
              if (fileInput.current) fileInput.current.value = ''
              setFile(null)
              setUrl(result.image)
              setSource(result.attribution)
              setLicense(result.license)
              setSelectedImage(result.image)
            }}>Select portrait</button>
          </div>
        </article>)}
      </div>}
      {selectedImage && selectedImage === url && !file && <p role="status">Portrait selected. Save it below to import a local copy.</p>}
    </div>
    <form className="management-body" onSubmit={event => {event.preventDefault(); mutation.mutate(false)}}><div className="form-grid"><label>Upload PNG, JPEG or WebP (up to 5 MB)<input type="file" ref={fileInput} accept="image/png,image/jpeg,image/webp" onChange={event => setFile(event.target.files?.[0] ?? null)}/></label><label>Or approved image URL / local reference<input maxLength={500} value={url} onChange={event => setUrl(event.target.value)} disabled={!!file}/></label><label>Source / attribution<input required={!!file || !!url} maxLength={300} value={source} onChange={event => setSource(event.target.value)}/></label><label>License / permission<input required={!!file || !!url} maxLength={300} value={license} onChange={event => setLicense(event.target.value)}/></label></div><div className="management-actions"><button className="button primary" disabled={mutation.isPending}>Save approved portrait</button><button className="button subtle" type="button" disabled={mutation.isPending} onClick={() => mutation.mutate(true)}>Use placeholder</button></div>{mutation.error && <p role="alert" className="form-error">{mutation.error.message}</p>}</form>
  </Panel>
}
