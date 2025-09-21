{{- /*
  Validation template - runs during render/install. It prevents using a hardcoded
  `auth.token` value unless `envName` is set to "dev". This enforces the policy
  that only dev may use an embedded token; staging/prod must use external secrets.
*/ -}}

{{- /*
  Validation rules:
  - auth.token (hardcoded token) is allowed only when:
      * envName == "dev" OR
      * envName == "staging" AND auth.allowLocalInStaging == true
  - For envName == "prod" the chart will fail if auth.token is set or auth.createSecret == true
*/ -}}

{{- if hasKey .Values "auth" }}
  {{- $tokenSet := ne .Values.auth.token "" }}
  {{- $env := .Values.envName | default "" }}

  {{- if and $tokenSet (ne $env "dev") (not (and (eq $env "staging") (eq .Values.auth.allowLocalInStaging true))) }}
    {{- fail "auth.token is set in values but envName is not dev or staging-with-allowLocalInStaging. Hardcoded tokens are only allowed in dev, or in staging when auth.allowLocalInStaging=true." }}
  {{- end }}

  {{- if and (eq $env "prod") (or $tokenSet (eq .Values.auth.createSecret true)) }}
    {{- fail "In production (envName=prod) auth.token must be empty and auth.createSecret must be false. Use external secret managers to provide credentials." }}
  {{- end }}
{{- end }}
