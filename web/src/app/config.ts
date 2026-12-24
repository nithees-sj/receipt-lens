/** Settings baked in at build time. The deploy workflow fills these from Terraform outputs. */
export const config = {
  apiBase: import.meta.env.VITE_API_BASE ?? '/api',
  cognitoEndpoint:
    import.meta.env.VITE_COGNITO_ENDPOINT ?? 'https://cognito-idp.ap-south-1.amazonaws.com/',
  memberClientId: import.meta.env.VITE_COGNITO_MEMBER_CLIENT_ID ?? '',
  sourceUrl: import.meta.env.VITE_SOURCE_URL ?? null,
  mock: import.meta.env.VITE_API_MOCK === 'true',
  /** How often to ask for updates while any bill is still being read. */
  pollMs: 2000,
} as const;
