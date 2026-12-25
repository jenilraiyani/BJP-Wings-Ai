import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { useFeedback } from '@/contexts/FeedbackContext'
import { api } from '@/services/api'

export function useProjectId(): number {
  return Number(useParams().projectId)
}

/** GET a path below the current project. Pass null to skip. */
export function useProjectData<T>(path: string | null, refetchMs?: (data: T | undefined) => number | false) {
  const id = useProjectId()
  return useQuery({
    queryKey: ['project', id, path],
    queryFn: () => api.get<T>(`/projects/${id}${path}`),
    enabled: path !== null,
    refetchInterval: refetchMs ? (q) => refetchMs(q.state.data) : undefined,
  })
}

/** Run a change, report the result and refresh everything shown for the project. */
export function useAction<A, R>(run: (base: string, input: A) => Promise<R>, options: {
  success?: string | ((result: R, input: A) => string | undefined)
  onSuccess?: (result: R, input: A) => void
} = {}) {
  const id = useProjectId()
  const client = useQueryClient()
  const { toast } = useFeedback()
  return useMutation({
    mutationFn: (input: A) => run(`/projects/${id}`, input),
    onSuccess: (result, input) => {
      const text = typeof options.success === 'function' ? options.success(result, input) : options.success
      if (text) toast(text)
      options.onSuccess?.(result, input)
    },
    onError: (error) => toast(error.message, 'bad'),
    onSettled: () => client.invalidateQueries({ queryKey: ['project', id] }),
  })
}
