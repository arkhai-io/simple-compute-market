{{- define "mediation-lane-double.name" -}}
{{- .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "mediation-lane-double.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "mediation-lane-double.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
The Service's name. It is not release-scoped: the double's committed leaf
certificate is issued for `mediation-double`, the origin the registry recommends
and every dispute credential names, in Compose lanes and local releases alike.
Two releases in one namespace would both claim it, so a namespace runs one
double.
*/}}
{{- define "mediation-lane-double.serviceName" -}}
mediation-double
{{- end -}}

{{- define "mediation-lane-double.selectorLabels" -}}
app.kubernetes.io/name: {{ include "mediation-lane-double.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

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
{{- define "mediation-lane-double.podLabels" -}}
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

{{- define "mediation-lane-double.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{ include "mediation-lane-double.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "mediation-lane-double.image" -}}
{{- $repository := .Values.image.repository | default ((.Values.global | default dict).imageRepository | default "") -}}
{{- $name := .Values.image.name -}}
{{- if $repository -}}
{{- $name = printf "%s/%s" $repository $name -}}
{{- end -}}
{{- if .Values.image.digest -}}
{{- printf "%s@%s" $name .Values.image.digest -}}
{{- else -}}
{{- printf "%s:%s" $name .Values.image.tag -}}
{{- end -}}
{{- end -}}
