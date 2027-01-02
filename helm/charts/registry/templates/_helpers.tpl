{{/*
charts/registry/templates/_helpers.tpl
*/}}

{{- define "registry.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "registry.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{- define "registry.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "registry.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "registry.selectorLabels" -}}
app.kubernetes.io/name: {{ include "registry.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
The labels a workload pod carries after its selector labels: global.podLabels
merged with the chart's own podLabels, the chart's own winning on a key both
set. Called with the root context as `root` and the pod's selector labels, as a
map, as `selector`. No chart sets a default for global.podLabels and this reads
it with an empty one, so a parent chart's reaches this chart as Helm passes any
global. A key naming one of the pod's selector labels would change which pods
the selector matches, so rendering refuses it, naming the key. Helm test pods
take none: they carry only the test labels.
*/}}
{{- define "registry.podLabels" -}}
{{- $global := (.root.Values.global | default dict).podLabels | default dict -}}
{{- $labels := dict -}}
{{- range $key, $value := merge (dict) (.root.Values.podLabels | default dict) $global -}}
{{- if hasKey $.selector $key -}}
{{- fail (printf "podLabels: %s is a selector label of this pod; a pod label cannot set it" $key) -}}
{{- end -}}
{{- $_ := set $labels $key (toString $value) -}}
{{- end -}}
{{- if $labels -}}
{{- toYaml $labels -}}
{{- end -}}
{{- end -}}

{{/*
Labels for this chart's Helm test pod. Every workload selector in the release
requires app.kubernetes.io/name, so a test pod carries the release's other
labels but never that one: selecting a workload's pods by its selector, as
`kubectl logs -l` or `kubectl logs deploy/...` does, never returns a test pod.
*/}}
{{- define "registry.testLabels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: test
{{- end }}

{{/*
Resolve the full image reference for the registry container.
Supports an optional global.imageRepository passed down from the parent.
*/}}
{{- define "registry.image" -}}
{{- $repo := .Values.image.repository -}}
{{- if and (not $repo) .Values.global -}}
  {{- $repo = .Values.global.imageRepository -}}
{{- end -}}
{{- $name := .Values.image.name -}}
{{- if $repo -}}
  {{- $name = printf "%s/%s" $repo $name -}}
{{- end -}}
{{- if .Values.image.digest -}}
{{- printf "%s@%s" $name .Values.image.digest -}}
{{- else -}}
{{- printf "%s:%s" $name .Values.image.tag -}}
{{- end -}}
{{- end }}

{{/*
Compose the RPC URL from global.rpc.host and global.rpc.port.
Mirrors the definition in the root chart's _helpers.tpl.
*/}}
{{- define "rpc.url" -}}
{{- printf "http://%s:%d" .Values.global.rpc.host (int .Values.global.rpc.port) -}}
{{- end }}

{{/*
PVC name backing the registry's SQLite indexer.db. Stable across
releases so reinstalls rebind existing indexed state.
*/}}
{{- define "registry.pvcName" -}}
{{- printf "%s-data" (include "registry.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end }}

{{/*
The ConfigMap holding the registry's rendered profile, config-production.env.
*/}}
{{- define "registry.configMapName" -}}
{{- printf "%s-config" (include "registry.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end }}

{{/*
Where the signer credential Secret's key is mounted. The rendered profile names
it as REGISTRY_AUTHORITY_CREDENTIAL_FILE, so the two cannot disagree.
*/}}
{{- define "registry.credentialFile" -}}
/var/run/secrets/arkhai/registry-identity/credential
{{- end }}

{{/*
One line of a dotenv profile, `NAME='value'`, from (list NAME value); nothing
for an unset value. The registry's dotenv reader decodes only `\\` and `\'` in a
single-quoted value, so backslashes are doubled before quotes are escaped, and
the value it reads is the one given, newlines included. Two values it cannot
read back are refused: one ending in a backslash, whose escaped form ends `\'`
and so reads as a quote rather than the line's end, and one holding `${`, which
the reader expands as a variable reference in every value, quoted or not.
*/}}
{{- define "registry.envLine" -}}
{{- $name := index . 0 -}}
{{- $value := index . 1 -}}
{{- if not (kindIs "invalid" $value) -}}
{{- $string := toString $value -}}
{{- if hasSuffix "\\" $string -}}
{{- fail (printf "registry setting %s must not end in a backslash, which its profile env file cannot carry" $name) -}}
{{- end -}}
{{- if contains "${" $string -}}
{{- fail (printf "registry setting %s must not contain ${, which the registry's profile reader expands as a variable" $name) -}}
{{- end -}}
{{- printf "%s='%s'" $name ($string | replace "\\" "\\\\" | replace "'" "\\'") -}}
{{- end -}}
{{- end }}

{{/*
The registry's ACTIVE_PROFILES: its rendered profile, then the secretProfile's
when one is named, which therefore overrides a setting both state.
*/}}
{{- define "registry.activeProfiles" -}}
{{- $profiles := list "production" -}}
{{- $secretProfile := .Values.secretProfile | default dict -}}
{{- if $secretProfile.secretName -}}
{{- $profiles = append $profiles (include "registry.secretProfileName" .) -}}
{{- end -}}
{{- join "," $profiles -}}
{{- end }}

{{/*
The pod variables of the registry and its migration: only the resolver
variables, since every setting is in a profile file under the configuration
directory and a pod variable would override it.
*/}}
{{- define "registry.resolverEnv" -}}
- name: CONFIG_DIRECTORY
  value: "/app/config"
- name: ACTIVE_PROFILES
  value: {{ include "registry.activeProfiles" . | quote }}
{{- end }}

{{/*
The profile files the registry and its migration read: the rendered profile,
and the secretProfile's when one is named.
*/}}
{{- define "registry.profileMounts" -}}
- name: config
  mountPath: /app/config/config-production.env
  subPath: config-production.env
  readOnly: true
{{- $secretProfile := .Values.secretProfile | default dict }}
{{- if $secretProfile.secretName }}
{{- $profile := include "registry.secretProfileName" . }}
- name: secret-profile
  mountPath: {{ printf "/app/config/config-%s.env" $profile | quote }}
  subPath: {{ printf "config-%s.env" $profile | quote }}
  readOnly: true
{{- end }}
{{- end }}

{{/*
The secretProfile's profile name, required with its secretName. `production`
is the rendered profile's, which a Secret's file would replace at the same path.
*/}}
{{- define "registry.secretProfileName" -}}
{{- $profile := required "registry secretProfile.profile is required with its secretName" .Values.secretProfile.profile -}}
{{- if eq $profile "production" -}}
{{- fail "registry secretProfile.profile must not be production, the profile the chart renders from its values" -}}
{{- end -}}
{{- $profile -}}
{{- end }}



{{/* Smoke-test profile helpers. Kept local to this subchart because Helm does
not expose root helper templates reliably inside dependency charts. */}}
{{- define "registry.smokeTestSecretName" -}}
{{- $smoke := dict -}}
{{- if .Values.global -}}
  {{- $smoke = .Values.global.smokeTests | default dict -}}
{{- end -}}
{{- $secret := $smoke.secret | default dict -}}
{{- if $secret.name -}}
{{- $secret.name -}}
{{- else -}}
{{- printf "%s-test-secret" .Release.Name -}}
{{- end -}}
{{- end }}

{{- define "registry.smokeTestConfigProfiles" -}}
{{- $smoke := dict -}}
{{- if .Values.global -}}
  {{- $smoke = .Values.global.smokeTests | default dict -}}
{{- end -}}
{{- $config := $smoke.config | default dict -}}
{{- $profiles := list -}}
{{- if $config.profileFiles -}}
  {{- range $profile := keys $config.profileFiles | sortAlpha -}}
    {{- $profiles = append $profiles $profile -}}
  {{- end -}}
{{- else if $config.profile -}}
  {{- $profiles = append $profiles $config.profile -}}
{{- end -}}
{{- join "," $profiles -}}
{{- end }}

{{- define "registry.smokeTestSecretProfiles" -}}
{{- $smoke := dict -}}
{{- if .Values.global -}}
  {{- $smoke = .Values.global.smokeTests | default dict -}}
{{- end -}}
{{- $secret := $smoke.secret | default dict -}}
{{- $internal := $secret.internal | default dict -}}
{{- $external := $secret.external | default dict -}}
{{- $profiles := list -}}
{{- if $secret.enabled -}}
  {{- if and (eq ($secret.type | default "internal") "internal") $internal.profileFiles -}}
    {{- range $profile := keys $internal.profileFiles | sortAlpha -}}
      {{- $profiles = append $profiles $profile -}}
    {{- end -}}
  {{- else if and (eq ($secret.type | default "internal") "external") $external.profileRefs -}}
    {{- range $profile := keys $external.profileRefs | sortAlpha -}}
      {{- $profiles = append $profiles $profile -}}
    {{- end -}}
  {{- else if $secret.profile -}}
    {{- $profiles = append $profiles $secret.profile -}}
  {{- end -}}
{{- end -}}
{{- join "," $profiles -}}
{{- end }}

{{- define "registry.smokeTestActiveProfiles" -}}
{{- $smoke := dict -}}
{{- if .Values.global -}}
  {{- $smoke = .Values.global.smokeTests | default dict -}}
{{- end -}}
{{- if $smoke.activeProfiles -}}
{{- $smoke.activeProfiles -}}
{{- else -}}
{{- $profiles := list -}}
{{- $configProfiles := include "registry.smokeTestConfigProfiles" . -}}
{{- if $configProfiles -}}
  {{- range $profile := splitList "," $configProfiles -}}
    {{- $profiles = append $profiles $profile -}}
  {{- end -}}
{{- end -}}
{{- $secretProfiles := include "registry.smokeTestSecretProfiles" . -}}
{{- if $secretProfiles -}}
  {{- range $profile := splitList "," $secretProfiles -}}
    {{- $profiles = append $profiles $profile -}}
  {{- end -}}
{{- end -}}
{{- join "," $profiles -}}
{{- end -}}
{{- end }}

{{- define "registry.smokeTestConfigVolumeMounts" -}}
{{- $smoke := dict -}}
{{- if .Values.global -}}
  {{- $smoke = .Values.global.smokeTests | default dict -}}
{{- end -}}
{{- $config := $smoke.config | default dict -}}
{{- if $config.profileFiles -}}
{{- range $profile := keys $config.profileFiles | sortAlpha }}
- name: helm-profile
  mountPath: /app/config/config-{{ $profile }}.yml
  subPath: config-{{ $profile }}.yml
  readOnly: true
{{- end -}}
{{- else if $config.profile }}
- name: helm-profile
  mountPath: /app/config/config-{{ $config.profile }}.yml
  subPath: config-{{ $config.profile }}.yml
  readOnly: true
{{- end -}}
{{- end }}

{{- define "registry.smokeTestSecretVolumeMounts" -}}
{{- $smoke := dict -}}
{{- if .Values.global -}}
  {{- $smoke = .Values.global.smokeTests | default dict -}}
{{- end -}}
{{- $secret := $smoke.secret | default dict -}}
{{- $internal := $secret.internal | default dict -}}
{{- $external := $secret.external | default dict -}}
{{- if $secret.enabled -}}
  {{- if and (eq ($secret.type | default "internal") "internal") $internal.profileFiles -}}
{{- range $profile := keys $internal.profileFiles | sortAlpha }}
- name: test-secret
  mountPath: /app/config/config-{{ $profile }}.yml
  subPath: config-{{ $profile }}.yml
  readOnly: true
{{- end -}}
  {{- else if and (eq ($secret.type | default "internal") "external") $external.profileRefs -}}
{{- range $profile := keys $external.profileRefs | sortAlpha }}
- name: test-secret
  mountPath: /app/config/config-{{ $profile }}.yml
  subPath: config-{{ $profile }}.yml
  readOnly: true
{{- end -}}
  {{- else if $secret.profile }}
- name: test-secret
  mountPath: /app/config/config-{{ $secret.profile }}.yml
  subPath: config-{{ $secret.profile }}.yml
  readOnly: true
  {{- end -}}
{{- end -}}
{{- end }}

{{- define "registry.smokeTestSecretVolume" -}}
{{- $smoke := dict -}}
{{- if .Values.global -}}
  {{- $smoke = .Values.global.smokeTests | default dict -}}
{{- end -}}
{{- $secret := $smoke.secret | default dict -}}
{{- if $secret.enabled }}
- name: test-secret
  secret:
    secretName: {{ include "registry.smokeTestSecretName" . }}
{{- end -}}
{{- end }}
