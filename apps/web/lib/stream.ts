import {staffHeaders} from './auth'

// Server-sent events over fetch, so the stream carries the console's Authorization header (EventSource cannot).
// Resumes with ?after=<last id> after a drop, the same cursor contract as the API's staff stream.
export type StreamHandlers = {
  onOpen: () => void
  onFrame: (event: string, data: string, id: string) => void
  onDrop: (status: number | null) => void   // null: network drop; a number: the HTTP status that ended it
}

export function openStream(url: string, handlers: StreamHandlers): () => void {
  const controller = new AbortController()
  void (async () => {
    let response: Response
    try {
      response = await fetch(url, {headers: staffHeaders({Accept: 'text/event-stream'}), signal: controller.signal, cache: 'no-store'})
    } catch {
      if (!controller.signal.aborted) handlers.onDrop(null)
      return
    }
    if (!response.ok || !response.body) { handlers.onDrop(response.status); return }
    handlers.onOpen()
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
    let buffer = ''
    try {
      for (;;) {
        const {value, done} = await reader.read()
        if (done) break
        buffer += value
        let split: number
        while ((split = buffer.search(/\r?\n\r?\n/)) >= 0) {
          const block = buffer.slice(0, split)
          buffer = buffer.slice(split).replace(/^\r?\n\r?\n/, '')
          let event = 'message', id = '', data: string[] = []
          for (const line of block.split(/\r?\n/)) {
            if (!line || line.startsWith(':')) continue
            const colon = line.indexOf(':')
            const field = colon < 0 ? line : line.slice(0, colon)
            const text = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
            if (field === 'event') event = text
            else if (field === 'data') data.push(text)
            else if (field === 'id') id = text
          }
          handlers.onFrame(event, data.join('\n'), id)
        }
      }
      if (!controller.signal.aborted) handlers.onDrop(null)
    } catch {
      if (!controller.signal.aborted) handlers.onDrop(null)
    }
  })()
  return () => controller.abort()
}
