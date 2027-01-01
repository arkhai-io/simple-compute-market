{{/*
charts/dev-env/templates/_helpers.tpl
*/}}

{{- define "dev-env.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "dev-env.fullname" -}}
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

{{- define "dev-env.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "dev-env.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "dev-env.selectorLabels" -}}
app.kubernetes.io/name: {{ include "dev-env.name" . }}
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
{{- define "dev-env.podLabels" -}}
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
Resolve the full image reference for the dev-env container.
Supports an optional global.imageRepository passed down from the parent.
*/}}
{{- define "dev-env.image" -}}
{{- $repo := .Values.image.repository -}}
{{- if and (not $repo) .Values.global -}}
  {{- $repo = .Values.global.imageRepository -}}
{{- end -}}
{{- if $repo -}}
{{- printf "%s/%s:%s" $repo .Values.image.name .Values.image.tag -}}
{{- else -}}
{{- printf "%s:%s" .Values.image.name .Values.image.tag -}}
{{- end -}}
{{- end }}

