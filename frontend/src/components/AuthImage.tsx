import { useQuery } from '@tanstack/react-query'
import { type ImgHTMLAttributes, useEffect, useState } from 'react'

import { apiBlob } from '@/lib/api/client'

interface AuthImageProps extends Omit<ImgHTMLAttributes<HTMLImageElement>, 'src'> {
  /** API path, e.g. `/photos/12/thumbnail` or `/items/5/qr`. */
  path: string
}

/**
 * <img> for API images. The API needs the bearer token, which a plain
 * <img src> cannot send, so the bytes are fetched and shown from a blob URL.
 */
export function AuthImage({ path, alt, className = '', ...props }: AuthImageProps) {
  const { data: blob, isError } = useQuery({
    queryKey: ['blob', path],
    queryFn: () => apiBlob(path),
    staleTime: Infinity, // stored images never change
    gcTime: 5 * 60_000,
  })
  const [url, setUrl] = useState<string | null>(null)

  useEffect(() => {
    if (!blob) return
    const objectUrl = URL.createObjectURL(blob)
    setUrl(objectUrl)
    return () => URL.revokeObjectURL(objectUrl)
  }, [blob])

  if (isError) {
    return (
      <div
        role="img"
        aria-label={alt}
        className={`flex items-center justify-center bg-neutral-100 text-xs text-neutral-400 ${className}`}
      >
        No image
      </div>
    )
  }
  if (!url) return <div className={`animate-pulse bg-neutral-100 ${className}`} aria-hidden="true" />
  return <img src={url} alt={alt} className={className} {...props} />
}
