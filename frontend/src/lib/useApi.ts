import { useCallback, useEffect, useRef, useState } from 'react'

export function useApi<T = any>(fn: () => Promise<T>, deps: any[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const nonce = useRef(0)

  const run = useCallback(() => {
    const id = ++nonce.current
    setLoading(true)
    fn()
      .then((d) => {
        if (id === nonce.current) {
          setData(d)
          setError(null)
        }
      })
      .catch((e) => {
        if (id === nonce.current) setError(e.message || String(e))
      })
      .finally(() => {
        if (id === nonce.current) setLoading(false)
      })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)

  useEffect(() => {
    run()
  }, [run])

  return { data, error, loading, reload: run }
}
