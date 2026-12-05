/** Character assets are served by Python's moipet:// scheme handler, which validates every path against the pack folder. */
export const assetUrl = (id: string, rel: string) =>
  (window as any).qt?.webChannelTransport ? `moipet://app/pack/${encodeURIComponent(id)}/${rel.split('/').map(encodeURIComponent).join('/')}` : `/pack/${id}/${rel}`

/**
 * Qt WebEngine does not allow fetch() on custom schemes (XHR works), and three.js loaders use fetch.
 * So binary assets are pulled with XHR and handed to loaders as blob: URLs.
 */
export function loadAssetBlobUrl(id: string, rel: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest()
    x.open('GET', assetUrl(id, rel)); x.responseType = 'blob'
    x.onload = () => (x.status === 200 ? resolve(URL.createObjectURL(x.response)) : reject(new Error(`asset ${x.status}`)))
    x.onerror = () => reject(new Error('asset load failed'))
    x.send()
  })
}
