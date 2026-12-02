import type { components } from './generated/schema'

export type Problem = components['schemas']['Problem']

export class ApiError extends Error {
  readonly status: number
  readonly problem?: Problem

  constructor(status: number, problem?: Problem) {
    super(problem?.detail ?? problem?.title ?? `API request failed (${status})`)
    this.name = 'ApiError'
    this.status = status
    this.problem = problem
  }
}

export function isProblem(value: unknown): value is Problem {
  if (!value || typeof value !== 'object') return false
  const p = value as Partial<Problem>
  return typeof p.type === 'string' && typeof p.title === 'string'
    && typeof p.status === 'number' && typeof p.code === 'string'
    && (p.detail === undefined || typeof p.detail === 'string')
}

export async function responseError(response: Response) {
  const value: unknown = await response.json().catch(() => undefined)
  return new ApiError(response.status, isProblem(value) ? value : undefined)
}
