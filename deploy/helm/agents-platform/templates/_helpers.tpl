{{- define "agents.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "agents.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else if contains (include "agents.name" .) .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name (include "agents.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "agents.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
app.kubernetes.io/name: {{ include "agents.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/* Selector labels of one component: include "agents.selector" (dict "ctx" . "component" "x") */}}
{{- define "agents.selector" -}}
app.kubernetes.io/name: {{ include "agents.name" .ctx }}
app.kubernetes.io/instance: {{ .ctx.Release.Name }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{/* <registry>/<name>:<tag>: include "agents.image" (dict "ctx" . "name" .Values.images.backend) */}}
{{- define "agents.image" -}}
{{- $tag := default .ctx.Chart.AppVersion .ctx.Values.images.tag -}}
{{- printf "%s/%s:%s" (trimSuffix "/" .ctx.Values.images.registry) .name $tag -}}
{{- end -}}

{{- define "agents.memoryHost" -}}
{{- printf "%s.%s.svc" .Values.memory.serviceName .Release.Namespace -}}
{{- end -}}

{{/* Pod and container security settings shared by every component. */}}
{{- define "agents.podSecurity" -}}
runAsNonRoot: true
seccompProfile:
  type: RuntimeDefault
{{- end -}}

{{- define "agents.containerSecurity" -}}
allowPrivilegeEscalation: false
capabilities:
  drop: ["ALL"]
{{- end -}}

{{/* Environment of the backend containers (orchestrator, migrations, memory). */}}
{{- define "agents.backendEnv" -}}
envFrom:
  - configMapRef:
      name: {{ include "agents.fullname" . }}-config
{{- if .Values.secrets.existingSecret }}
  - secretRef:
      name: {{ .Values.secrets.existingSecret }}
{{- end }}
env:
  - name: DATABASE_URL
    valueFrom:
      secretKeyRef:
        name: {{ required "database.existingSecret is required" .Values.database.existingSecret }}
        key: {{ .Values.database.uriKey }}
{{- end -}}

{{/* /tmp as an emptyDir: the backend root filesystem is read-only. */}}
{{- define "agents.tmpVolume" -}}
- name: tmp
  emptyDir: {}
{{- end -}}
