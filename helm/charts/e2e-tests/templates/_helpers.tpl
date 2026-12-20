{{/*
charts/e2e-tests/templates/_helpers.tpl
*/}}

{{- define "e2e-tests.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "e2e-tests.fullname" -}}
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

{{- define "e2e-tests.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "e2e-tests.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "e2e-tests.selectorLabels" -}}
app.kubernetes.io/name: {{ include "e2e-tests.name" . }}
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
{{- define "e2e-tests.podLabels" -}}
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
{{- define "e2e-tests.testLabels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: test
{{- end }}

{{/*
Resolve the integration test image. Prefers .Values.integrationTests.repository,
falls back to global.imageRepository, then bare image name.
*/}}
{{- define "e2e-tests.image" -}}
{{- $repo := .Values.integrationTests.repository -}}
{{- if and (not $repo) .Values.global -}}
  {{- $repo = .Values.global.imageRepository | default "" -}}
{{- end -}}
{{- $name := .Values.integrationTests.name -}}
{{- if $repo -}}
  {{- $name = printf "%s/%s" $repo $name -}}
{{- end -}}
{{- if .Values.integrationTests.digest -}}
{{- printf "%s@%s" $name .Values.integrationTests.digest -}}
{{- else -}}
{{- printf "%s:%s" $name .Values.integrationTests.tag -}}
{{- end -}}
{{- end }}

{{/*
Name of the ConfigMap holding the e2e-tests profile, rendered from config.
*/}}
{{- define "e2e-tests.configMapName" -}}
{{- printf "%s-profile" (include "e2e-tests.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end }}

{{/*
Name of the e2e credentials Secret.
*/}}
{{- define "e2e-tests.secretName" -}}
{{- required "e2e-tests.secretName must reference a pre-existing Secret" .Values.secretName -}}
{{- end }}
