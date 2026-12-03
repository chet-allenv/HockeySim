type Metadata = Record<string, {value?: string}>
type CommonsFile = {
  pageid: number
  title: string
  index?: number
  imageinfo?: {thumburl?: string; descriptionurl?: string; extmetadata?: Metadata}[]
}

function isHttpsHost(value: string | undefined, host: string): value is string {
  if (!value) return false
  try {
    const url = new URL(value)
    return url.protocol === 'https:' && url.hostname === host && !url.username && !url.password
  } catch {
    return false
  }
}

export async function findCommonsPortraits(query: string) {
  const params = new URLSearchParams({
    action: 'query', format: 'json', formatversion: '2', origin: '*',
    generator: 'search', gsrsearch: query, gsrnamespace: '6', gsrlimit: '12',
    prop: 'imageinfo', iiprop: 'url|extmetadata', iiurlwidth: '320',
    iiextmetadatafilter: 'Artist|LicenseShortName|LicenseUrl',
  })
  const response = await fetch(`https://commons.wikimedia.org/w/api.php?${params}`, {
    credentials: 'omit', referrerPolicy: 'no-referrer', signal: AbortSignal.timeout(15000),
  })
  if (!response.ok) throw new Error('Wikimedia Commons is unavailable. Try again or browse images manually.')
  const data: {error?: unknown; query?: {pages?: CommonsFile[]}} = await response.json()
  if (data.error) throw new Error('Wikimedia Commons could not complete this search.')
  return (data.query?.pages ?? []).sort((a, b) => (a.index ?? 0) - (b.index ?? 0)).flatMap(page => {
    const file = page.imageinfo?.[0]
    const image = file?.thumburl
    const source = file?.descriptionurl
    const license = file?.extmetadata?.LicenseShortName?.value?.trim()
    const licenseUrl = file?.extmetadata?.LicenseUrl?.value
    if (!isHttpsHost(image, 'upload.wikimedia.org') || image.length > 500 || !isHttpsHost(source, 'commons.wikimedia.org') || source.length > 300 || !license) return []
    if (!/^(CC BY(?:-SA)? [\d.]+|CC0(?: [\d.]+)?|Public domain)$/i.test(license)) return []
    const template = document.createElement('template')
    template.innerHTML = file?.extmetadata?.Artist?.value ?? ''
    const artist = template.content.textContent?.replace(/\s+/g, ' ').trim() || 'See source page'
    const attribution = `${artist} · ${source}`
    if (attribution.length > 300 && !/^(CC0|Public domain)/i.test(license)) return []
    return [{id: page.pageid, title: page.title.replace(/^File:/, ''), image, source, artist, attribution: attribution.length <= 300 ? attribution : source, license, licenseUrl: isHttpsHost(licenseUrl, 'creativecommons.org') ? licenseUrl : undefined}]
  })
}
