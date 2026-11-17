import { useQuery } from '@tanstack/react-query'

import { api } from '@/lib/api/client'

export interface Readiness {
  status: 'ok' | 'unavailable'
  database: 'ok' | 'unavailable'
}

export function useReadiness() {
  return useQuery({
    queryKey: ['health', 'ready'],
    queryFn: () => api.get<Readiness>('/health/ready'),
    refetchInterval: 30_000,
    retry: false,
  })
}
