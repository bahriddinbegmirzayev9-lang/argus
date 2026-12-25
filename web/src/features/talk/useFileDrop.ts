import { useEffect, useRef, useState } from 'react'

const hasFiles = (e: DragEvent) => e.dataTransfer?.types.includes('Files') ?? false

/** Files can be dropped anywhere on the page. Returns whether some are being held over it now. */
export function useFileDrop(onDrop: (files: File[], folders: number) => void): boolean {
  const [over, setOver] = useState(false)
  const latest = useRef(onDrop)
  useEffect(() => {
    latest.current = onDrop
  }, [onDrop])
  useEffect(() => {
    // Moving onto a child leaves the parent, so entering and leaving are counted.
    let depth = 0
    const enter = (e: DragEvent) => {
      if (!hasFiles(e)) return
      depth++
      setOver(true)
    }
    const leave = (e: DragEvent) => {
      if (hasFiles(e) && --depth <= 0) setOver(false)
    }
    const move = (e: DragEvent) => {
      if (!hasFiles(e)) return
      e.preventDefault()
      e.dataTransfer!.dropEffect = 'copy'
    }
    const drop = (e: DragEvent) => {
      if (!hasFiles(e)) return
      e.preventDefault()
      depth = 0
      setOver(false)
      const items = [...e.dataTransfer!.items].filter((item) => item.kind === 'file')
      // A folder looks like a file that cannot be read.
      const isFolder = items.map((item) => item.webkitGetAsEntry()?.isDirectory ?? false)
      const files = items.map((item) => item.getAsFile())
      latest.current(
        files.filter((file, i): file is File => file !== null && !isFolder[i]),
        isFolder.filter(Boolean).length,
      )
    }
    window.addEventListener('dragenter', enter)
    window.addEventListener('dragleave', leave)
    window.addEventListener('dragover', move)
    window.addEventListener('drop', drop)
    return () => {
      window.removeEventListener('dragenter', enter)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('dragover', move)
      window.removeEventListener('drop', drop)
    }
  }, [])
  return over
}
