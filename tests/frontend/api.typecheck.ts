import type { createWebApi } from '../../frontend/src/api/client'

// This function is never executed. The root test type check verifies the contract errors.
export function checkApiContract(api: ReturnType<typeof createWebApi>) {
  // @ts-expect-error The contract has no public registration endpoint.
  void api.client.POST('/api/v1/auth/register', { body: {} })
  // @ts-expect-error A course ID is required.
  void api.client.GET('/api/v1/courses/{course_id}')
  // @ts-expect-error Source selection is required for a summary.
  void api.client.POST('/api/v1/courses/{course_id}/summaries', { params: { path: { course_id: 'course-1' } }, body: {} })
  // @ts-expect-error The web helper does not accept a mobile client override.
  void api.login({ portal_id: 'OGR-1001', password: 'mock-password', client: 'mobile' })
}
