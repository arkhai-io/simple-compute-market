{{- define "bare-metal-storefront.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "bare-metal-storefront.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name (include "bare-metal-storefront.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "bare-metal-storefront.selectorLabels" -}}
app.kubernetes.io/name: {{ include "bare-metal-storefront.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: bare-metal-storefront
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
{{- define "bare-metal-storefront.podLabels" -}}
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

{{- define "bare-metal-storefront.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{ include "bare-metal-storefront.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/*
Labels for this chart's Helm test pod. Every workload selector in the release
requires app.kubernetes.io/name, so a test pod carries the release's other
labels but never that one: selecting a workload's pods by its selector, as
`kubectl logs -l` or `kubectl logs deploy/...` does, never returns a test pod.
*/}}
{{- define "bare-metal-storefront.testLabels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: test
{{- end -}}

{{- define "bare-metal-storefront.image" -}}
{{- $repository := .Values.image.repository | default .Values.global.imageRepository -}}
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

{{- define "bare-metal-storefront.pvcName" -}}
{{- if .Values.persistence.existingClaim -}}
{{- .Values.persistence.existingClaim -}}
{{- else -}}
{{- printf "%s-data" (include "bare-metal-storefront.fullname" .) -}}
{{- end -}}
{{- end -}}

{{- define "bare-metal-storefront.configMapName" -}}
{{- printf "%s-config" (include "bare-metal-storefront.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
The Service's URL, which the storefront advertises as its base_url unless its
configuration states one.
*/}}
{{- define "bare-metal-storefront.serviceUrl" -}}
{{- printf "http://%s:%d" (include "bare-metal-storefront.fullname" .) (int .Values.port) -}}
{{- end -}}

{{/*
Key lookup as the storefront's loader does it: configuration keys are matched
case-insensitively at every level, so every key the chart reads or writes is
matched the same way; otherwise `Port` would slip past the port check and sit
beside the value the chart writes.

`bare-metal-storefront.foldedKey`: the key under which `doc` holds `name`
(lowercase), in whatever spelling it was written, or "".
*/}}
{{- define "bare-metal-storefront.foldedKey" -}}
{{- $found := "" -}}
{{- range $key, $_ := .doc -}}
{{- if eq (lower $key) $.name -}}{{- $found = $key -}}{{- end -}}
{{- end -}}
{{- $found -}}
{{- end -}}

{{/*
Refuse a mapping, at any depth, that states one key in two spellings: the
loader would merge them in an order nobody chose.
Argument: dict with `path` (dotted, for the message) and `value`.
*/}}
{{- define "bare-metal-storefront.refuseFoldedDuplicates" -}}
{{- $path := .path -}}
{{- if kindIs "map" .value -}}
  {{- $seen := dict -}}
  {{- range $key, $item := .value -}}
    {{- $folded := lower $key -}}
    {{- if hasKey $seen $folded -}}
      {{- fail (printf "bare-metal storefront %s states both %q and %q; state one" $path (index $seen $folded) $key) -}}
    {{- end -}}
    {{- $_ := set $seen $folded $key -}}
    {{- include "bare-metal-storefront.refuseFoldedDuplicates" (dict "path" (printf "%s.%s" $path $key) "value" $item) -}}
  {{- end -}}
{{- else if kindIs "slice" .value -}}
  {{- range $index, $item := .value -}}
    {{- include "bare-metal-storefront.refuseFoldedDuplicates" (dict "path" (printf "%s[%d]" $path $index) "value" $item) -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
`bare-metal-storefront.foldedMap`: the mapping `doc` holds under `name`, as
JSON for fromJson, or {} when absent. JSON keeps every value's type through the
round trip.
*/}}
{{- define "bare-metal-storefront.foldedMap" -}}
{{- $key := include "bare-metal-storefront.foldedKey" . -}}
{{- $value := dict -}}
{{- if $key -}}{{- $value = index .doc $key | default dict -}}{{- end -}}
{{- toJson $value -}}
{{- end -}}

{{/*
`bare-metal-storefront.foldedValue`: the scalar `doc` holds under `name`,
matched in any spelling, as a string, or "" when absent.
*/}}
{{- define "bare-metal-storefront.foldedValue" -}}
{{- $key := include "bare-metal-storefront.foldedKey" . -}}
{{- if $key -}}{{- index .doc $key | toString -}}{{- end -}}
{{- end -}}

{{/*
Whether `principals` (a list of scheme-tagged identities, its keys matched in
any spelling) includes `principal`. Returns "true" or "".
*/}}
{{- define "bare-metal-storefront.includesPrincipal" -}}
{{- $found := false -}}
{{- range $candidate := (.principals | default list) -}}
{{- $scheme := include "bare-metal-storefront.foldedValue" (dict "doc" $candidate "name" "scheme") -}}
{{- $identifier := include "bare-metal-storefront.foldedValue" (dict "doc" $candidate "name" "identifier") -}}
{{- if and (eq $scheme $.principal.scheme) (eq $identifier $.principal.identifier) -}}
{{- $found = true -}}
{{- end -}}
{{- end -}}
{{- if $found -}}true{{- end -}}
{{- end -}}

{{/*
The umbrella release's internal registry URL, when the release has one: the
umbrella's `global.registry` and `global.registryIdentity`. Installed alone, the
chart has neither, and this is "".
*/}}
{{- define "bare-metal-storefront.internalRegistryUrl" -}}
{{- $global := .Values.global | default dict -}}
{{- if and $global.registry $global.registryIdentity -}}
{{- $host := default (printf "%s-registry" .Release.Name) $global.registry.host -}}
{{- printf "http://%s:%d" $host (int $global.registry.port) -}}
{{- end -}}
{{- end -}}

{{/*
The umbrella release's provisioning service URL, when the release has one:
the umbrella's `global.provisioning` and `global.provisioningIdentity`, or "".
*/}}
{{- define "bare-metal-storefront.internalProvisioningUrl" -}}
{{- $global := .Values.global | default dict -}}
{{- if and $global.provisioning $global.provisioningIdentity -}}
{{- printf "http://%s:%d" $global.provisioning.host (int $global.provisioning.port) -}}
{{- end -}}
{{- end -}}

{{/*
The storefront's CA bundle, as JSON for fromJson: `configMapName` or
`secretName`, whichever names the source ("" for the other), and its `key`. Both
empty is no bundle. The chart names no CA of its own: a deployment supplies the
ConfigMap or Secret, and the storefront's payments client trusts its payments
service under it, through the `[Settlement.arkhai_payments].ca_bundle_path` the
chart derives from the mount (`bare-metal-storefront.deriveCaBundlePath`).
Naming both sources is refused, as is a source without its key.
*/}}
{{- define "bare-metal-storefront.caBundle" -}}
{{- $bundle := .Values.caBundle | default dict -}}
{{- $configMap := $bundle.configMapName | default "" -}}
{{- $secret := $bundle.secretName | default "" -}}
{{- if and $configMap $secret -}}
  {{- fail (printf "bare-metal storefront caBundle names both configMapName %q and secretName %q; name one" $configMap $secret) -}}
{{- end -}}
{{- $key := "" -}}
{{- if or $configMap $secret -}}
  {{- $key = required "bare-metal storefront caBundle.key is required with its source" $bundle.key -}}
{{- end -}}
{{- toJson (dict "configMapName" $configMap "secretName" $secret "key" $key) -}}
{{- end -}}

{{/*
Where the signing credential Secret key mounts, the file the derived
`Identity.credential_file` names.
*/}}
{{- define "bare-metal-storefront.credentialFile" -}}/var/run/secrets/arkhai/storefront-identity/credential{{- end -}}

{{/*
`bare-metal-storefront.deriveCredentialFile`: set `Identity.credential_file` in
`cfg`, in place, to the file the chart mounts `identity.credentialSecret`'s key
as; where `cfg` states another path, refuse it naming both. The path is derived
from the mount rather than configured beside it, so the two cannot disagree: a
path naming no mounted file would refuse the storefront's start. Keys are matched
in any spelling, as the loader matches them.
Argument: dict with `root` (the chart root) and `cfg` (the configuration, nulls
removed).
*/}}
{{- define "bare-metal-storefront.deriveCredentialFile" -}}
{{- $file := include "bare-metal-storefront.credentialFile" .root -}}
{{- $identityKey := include "bare-metal-storefront.foldedKey" (dict "doc" .cfg "name" "identity") | default "Identity" -}}
{{- $identity := index .cfg $identityKey | default dict -}}
{{- $pathKey := include "bare-metal-storefront.foldedKey" (dict "doc" $identity "name" "credential_file") -}}
{{- if $pathKey -}}
  {{- $stated := toString (index $identity $pathKey) -}}
  {{- if ne $stated $file -}}
    {{- fail (printf "bare-metal storefront config %s.%s %q differs from %q, where the chart mounts its identity.credentialSecret; state that path or none" $identityKey $pathKey $stated $file) -}}
  {{- end -}}
{{- else -}}
  {{- $_ := set $identity "credential_file" $file -}}
  {{- $_ := set .cfg $identityKey $identity -}}
{{- end -}}
{{- end -}}

{{/*
Where the CA bundle mounts, the file the derived ca_bundle_path names.
*/}}
{{- define "bare-metal-storefront.caBundleDirectory" -}}/etc/arkhai/ca{{- end -}}
{{- define "bare-metal-storefront.caBundleFile" -}}/etc/arkhai/ca/ca-bundle.pem{{- end -}}

{{/*
The configuration's `[Settlement.arkhai_payments]` section, matched in any
spelling at each level and with its nulls removed, as JSON for fromJson, or {}
when the configuration has none.
*/}}
{{- define "bare-metal-storefront.paymentsSection" -}}
{{- $cfg := deepCopy (.Values.config | default dict) -}}
{{- include "bare-metal-storefront.dropNulls" $cfg -}}
{{- $settlement := include "bare-metal-storefront.foldedMap" (dict "doc" $cfg "name" "settlement") | fromJson -}}
{{- include "bare-metal-storefront.foldedMap" (dict "doc" $settlement "name" "arkhai_payments") -}}
{{- end -}}

{{/*
`bare-metal-storefront.deriveCaBundlePath`: where the values name a CA bundle,
set `[Settlement.arkhai_payments].ca_bundle_path` in `cfg`, in place, to the file
the chart mounts it as; where `cfg` states another path, refuse it naming both.
The path is derived from the mount's presence rather than configured beside it,
so the two cannot disagree: a path naming no mounted file would leave the
payments client with no bundle to load. Only the payments client reads the
bundle, so one named while `cfg` has no `[Settlement.arkhai_payments]` section is
refused rather than given a section of its own. Keys are matched in any
spelling, as the loader matches them. With no bundle named, `cfg` is left as it
is.
Argument: dict with `root` (the chart root) and `cfg` (the configuration, nulls
removed).
*/}}
{{- define "bare-metal-storefront.deriveCaBundlePath" -}}
{{- $bundle := include "bare-metal-storefront.caBundle" .root | fromJson -}}
{{- if or $bundle.configMapName $bundle.secretName -}}
  {{- $file := include "bare-metal-storefront.caBundleFile" .root -}}
  {{- $settlement := index .cfg (include "bare-metal-storefront.foldedKey" (dict "doc" .cfg "name" "settlement")) | default dict -}}
  {{- $sectionKey := include "bare-metal-storefront.foldedKey" (dict "doc" $settlement "name" "arkhai_payments") -}}
  {{- $payments := dict -}}
  {{- if $sectionKey -}}{{- $payments = index $settlement $sectionKey | default dict -}}{{- end -}}
  {{- if not $payments -}}
    {{- fail "bare-metal storefront names caBundle, which only its payments client reads, but its config states no Settlement.arkhai_payments section" -}}
  {{- end -}}
  {{- $pathKey := include "bare-metal-storefront.foldedKey" (dict "doc" $payments "name" "ca_bundle_path") -}}
  {{- if $pathKey -}}
    {{- $stated := toString (index $payments $pathKey) -}}
    {{- if ne $stated $file -}}
      {{- fail (printf "bare-metal storefront config Settlement.%s.%s %q differs from %q, where the chart mounts its caBundle; state that path or none" $sectionKey $pathKey $stated $file) -}}
    {{- end -}}
  {{- else -}}
    {{- $_ := set $payments "ca_bundle_path" $file -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
What decides how the storefront process loads its configuration and reaches its
payments service, rendered once for its Deployment and once for its payments
check test pod, so the two cannot drift: the container's environment, the
configuration, overlay, address-book, and CA-bundle mounts, and their volumes.
Each takes the chart root and renders list items at column zero.

`bare-metal-storefront.env`: XDG_CONFIG_HOME alone, which selects the
configuration loaded and is no storefront setting. Every other value, the signing
credential, the payments key and the CA bundle's path among them, is in a mounted
file.
*/}}
{{- define "bare-metal-storefront.env" -}}
- name: XDG_CONFIG_HOME
  value: /etc
{{- end -}}

{{/*
`bare-metal-storefront.configMounts`: storefront.json, the signing credential,
the Secret overlay when `secret` names one, the Alkahest address book when one is
named, and the CA bundle when one is named, each read-only.
*/}}
{{- define "bare-metal-storefront.configMounts" -}}
{{- $bundle := include "bare-metal-storefront.caBundle" . | fromJson -}}
- name: config
  mountPath: /etc/arkhai/storefront.json
  subPath: storefront.json
  readOnly: true
- name: storefront-identity
  mountPath: {{ include "bare-metal-storefront.credentialFile" . | dir | quote }}
  readOnly: true
{{- if .Values.secret.secretName }}
- name: secrets
  mountPath: /etc/arkhai/storefront.secrets.toml
  subPath: storefront.secrets.toml
  readOnly: true
{{- end }}
{{- if .Values.alkahestAddressBook.configMapName }}
- name: alkahest-address-book
  mountPath: {{ .Values.alkahestAddressBook.mountPath | quote }}
  readOnly: true
{{- end }}
{{- if or $bundle.configMapName $bundle.secretName }}
- name: ca-bundle
  mountPath: {{ include "bare-metal-storefront.caBundleDirectory" . | quote }}
  readOnly: true
{{- end }}
{{- end -}}

{{/*
`bare-metal-storefront.configVolumes`: the volumes
`bare-metal-storefront.configMounts` mounts.
*/}}
{{- define "bare-metal-storefront.configVolumes" -}}
{{- $bundle := include "bare-metal-storefront.caBundle" . | fromJson -}}
- name: config
  configMap:
    name: {{ include "bare-metal-storefront.configMapName" . | quote }}
    items:
      - key: storefront.json
        path: storefront.json
- name: storefront-identity
  secret:
    secretName: {{ required "bare-metal storefront identity.credentialSecret.name is required" .Values.identity.credentialSecret.name | quote }}
    items:
      - key: {{ required "bare-metal storefront identity.credentialSecret.key is required" .Values.identity.credentialSecret.key | quote }}
        path: {{ include "bare-metal-storefront.credentialFile" . | base | quote }}
{{- if .Values.secret.secretName }}
- name: secrets
  secret:
    secretName: {{ .Values.secret.secretName | quote }}
    items:
      - key: {{ .Values.secret.configKey | quote }}
        path: storefront.secrets.toml
{{- end }}
{{- if .Values.alkahestAddressBook.configMapName }}
- name: alkahest-address-book
  configMap:
    name: {{ .Values.alkahestAddressBook.configMapName | quote }}
    items:
      - key: {{ .Values.alkahestAddressBook.key | quote }}
        path: {{ .Values.alkahestAddressBook.key | quote }}
{{- end }}
{{- if $bundle.configMapName }}
- name: ca-bundle
  configMap:
    name: {{ $bundle.configMapName | quote }}
    items:
      - key: {{ $bundle.key | quote }}
        path: ca-bundle.pem
{{- else if $bundle.secretName }}
- name: ca-bundle
  secret:
    secretName: {{ $bundle.secretName | quote }}
    items:
      - key: {{ $bundle.key | quote }}
        path: ca-bundle.pem
{{- end }}
{{- end -}}

{{/*
A values file's `null` removes what it names, whether or not Helm's merge removed
it: under the supported Helm release, a parent's `null` for a subchart is dropped
only where the subchart's own defaults define the key, and the umbrella or an
overlay supplies `config`'s keys and `internalRegistryTrust`. So the chart reads
both with every `null` removed, and the storefront's document renders as it would
had the removed key never been stated.

`bare-metal-storefront.dropNulls`: remove, in place, every key whose value is `null`
from the mapping `.`, at every depth, inside list elements too; a `null` list
element stays.
*/}}
{{- define "bare-metal-storefront.dropNulls" -}}
{{- if kindIs "map" . -}}
  {{- range $key, $value := . -}}
    {{- if kindIs "invalid" $value -}}
      {{- $_ := unset $ $key -}}
    {{- else -}}
      {{- include "bare-metal-storefront.dropNulls" $value -}}
    {{- end -}}
  {{- end -}}
{{- else if kindIs "slice" . -}}
  {{- range $item := . -}}
    {{- include "bare-metal-storefront.dropNulls" $item -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
Render the public storefront document, `storefront.json`.

`config` is the storefront's own configuration and passes through with its
`null` keys removed. The chart supplies no service default and does not validate
the service's settings, which the storefront does at startup. The chart adds only
what the release knows -- the port its container, probes, and Service share, the
Service's URL, and the database path under the persistence mount; and, in an
umbrella release, its internal registry, with the trust stated as
`internalRegistryTrust` written under its URL, and a `default` site for its
provisioning service -- and, except for the port, only where the configuration
does not state it. In an umbrella release it refuses parts that disagree: trust
that omits the release's registry identity, and a site bound to the release's
provisioning service whose service peer omits its provisioning principal. See
openspec/specs/deployment-state/spec.md, "A storefront chart passes service
configuration through".
*/}}
{{- define "bare-metal-storefront.configDocument" -}}
{{- $cfg := deepCopy (.Values.config | default dict) -}}
{{- include "bare-metal-storefront.dropNulls" $cfg -}}
{{- include "bare-metal-storefront.refuseFoldedDuplicates" (dict "path" "config" "value" $cfg) -}}
{{- $portKey := include "bare-metal-storefront.foldedKey" (dict "doc" $cfg "name" "port") -}}
{{- if $portKey -}}
  {{- $stated := index $cfg $portKey -}}
  {{- if not (or (kindIs "float64" $stated) (kindIs "int64" $stated) (kindIs "int" $stated)) -}}
    {{- fail (printf "bare-metal storefront config.%s must be a number" $portKey) -}}
  {{- end -}}
  {{- if ne (float64 $stated) (float64 .Values.port) -}}
    {{- fail (printf "bare-metal storefront config.%s %v differs from the chart's port %v" $portKey $stated .Values.port) -}}
  {{- end -}}
{{- end -}}
{{- $_ := set $cfg ($portKey | default "port") (int .Values.port) -}}
{{- if not (include "bare-metal-storefront.foldedKey" (dict "doc" $cfg "name" "base_url")) -}}
  {{- $_ := set $cfg "base_url" (include "bare-metal-storefront.serviceUrl" .) -}}
{{- end -}}
{{- if not (include "bare-metal-storefront.foldedKey" (dict "doc" $cfg "name" "db_path")) -}}
  {{- $_ := set $cfg "db_path" (printf "%s/bare-metal-storefront.db" (trimSuffix "/" .Values.persistence.mountPath)) -}}
{{- end -}}

{{- /* Registry: the umbrella's internal registry, its trust stated outside config. */ -}}
{{- $registryKey := include "bare-metal-storefront.foldedKey" (dict "doc" $cfg "name" "registry") | default "registry" -}}
{{- $registry := index $cfg $registryKey | default dict -}}
{{- $trust := deepCopy (.Values.internalRegistryTrust | default dict) -}}
{{- include "bare-metal-storefront.dropNulls" $trust -}}
{{- $internalRegistry := include "bare-metal-storefront.internalRegistryUrl" . -}}
{{- if include "bare-metal-storefront.foldedKey" (dict "doc" $registry "name" "urls") -}}
  {{- if $trust -}}
    {{- fail "bare-metal storefront states internalRegistryTrust and config registry.urls; internalRegistryTrust applies only to the release's internal registry" -}}
  {{- end -}}
{{- else if $internalRegistry -}}
  {{- if not $trust -}}
    {{- fail "bare-metal storefront uses the release's internal registry and requires internalRegistryTrust" -}}
  {{- end -}}
  {{- $active := .Values.global.registryIdentity -}}
  {{- if ne ($trust.authority | default "") $active.authority -}}
    {{- fail (printf "bare-metal storefront internalRegistryTrust.authority %q differs from the release's registry authority %q" ($trust.authority | default "") $active.authority) -}}
  {{- end -}}
  {{- if not (include "bare-metal-storefront.includesPrincipal" (dict "principals" $trust.principals "principal" $active.principal)) -}}
    {{- fail "bare-metal storefront internalRegistryTrust.principals must include the release's registry principal" -}}
  {{- end -}}
  {{- $authoritiesKey := include "bare-metal-storefront.foldedKey" (dict "doc" $registry "name" "authorities") | default "authorities" -}}
  {{- $authorities := index $registry $authoritiesKey | default dict -}}
  {{- if include "bare-metal-storefront.foldedKey" (dict "doc" $authorities "name" (lower $internalRegistry)) -}}
    {{- fail (printf "bare-metal storefront states internalRegistryTrust and config registry.authorities[%q]; state one" $internalRegistry) -}}
  {{- end -}}
  {{- $_ := set $authorities $internalRegistry (dict "authority" $trust.authority "principals" $trust.principals) -}}
  {{- $_ := set $registry $authoritiesKey $authorities -}}
  {{- $_ := set $registry "urls" (list $internalRegistry) -}}
  {{- $_ := set $cfg $registryKey $registry -}}
{{- else if $trust -}}
  {{- fail "bare-metal storefront states internalRegistryTrust, but the release has no internal registry" -}}
{{- end -}}

{{- /* Sites: a `default` site for the umbrella's provisioning service, and every
site bound to it trusted through a service peer naming its principal. */ -}}
{{- $internalProvisioning := include "bare-metal-storefront.internalProvisioningUrl" . -}}
{{- if $internalProvisioning -}}
  {{- $capacityKey := include "bare-metal-storefront.foldedKey" (dict "doc" $cfg "name" "capacity") | default "capacity" -}}
  {{- $capacity := index $cfg $capacityKey | default dict -}}
  {{- $sitesKey := include "bare-metal-storefront.foldedKey" (dict "doc" $capacity "name" "sites") -}}
  {{- if not $sitesKey -}}
    {{- $sitesKey = "sites" -}}
    {{- $_ := set $capacity $sitesKey (dict "default" $internalProvisioning) -}}
    {{- $_ := set $cfg $capacityKey $capacity -}}
  {{- end -}}
  {{- $active := .Values.global.provisioningIdentity -}}
  {{- $identity := include "bare-metal-storefront.foldedMap" (dict "doc" $cfg "name" "identity") | fromJson -}}
  {{- $peers := include "bare-metal-storefront.foldedMap" (dict "doc" $identity "name" "service_peers") | fromJson -}}
  {{- range $siteID, $siteURL := (index $capacity $sitesKey | default dict) -}}
    {{- if eq (trimSuffix "/" (toString $siteURL)) $internalProvisioning -}}
      {{- $trusted := false -}}
      {{- range $peerID, $peer := $peers -}}
        {{- $role := include "bare-metal-storefront.foldedValue" (dict "doc" $peer "name" "role") -}}
        {{- $peerSite := include "bare-metal-storefront.foldedValue" (dict "doc" $peer "name" "site_id") -}}
        {{- $principalsKey := include "bare-metal-storefront.foldedKey" (dict "doc" $peer "name" "principals") -}}
        {{- $principals := list -}}
        {{- if $principalsKey -}}{{- $principals = index $peer $principalsKey -}}{{- end -}}
        {{- if and (eq $role "service") (eq $peerSite $siteID) (include "bare-metal-storefront.includesPrincipal" (dict "principals" $principals "principal" $active)) -}}
          {{- $trusted = true -}}
        {{- end -}}
      {{- end -}}
      {{- if not $trusted -}}
        {{- fail (printf "bare-metal storefront needs an Identity.service_peers entry with role \"service\" for site %s that includes the release's provisioning principal" $siteID) -}}
      {{- end -}}
    {{- end -}}
  {{- end -}}
{{- end -}}
{{- include "bare-metal-storefront.deriveCaBundlePath" (dict "root" . "cfg" $cfg) -}}
{{- include "bare-metal-storefront.deriveCredentialFile" (dict "root" . "cfg" $cfg) -}}
{{- /* JSON, not YAML: Helm's YAML encoder leaves a string bare unless it
would read back as a 64-bit number, so a 160-bit EVM address is emitted
unquoted and a YAML loader reads it as an integer. JSON quotes every string. */ -}}
{{- toPrettyJson $cfg -}}
{{- end -}}
