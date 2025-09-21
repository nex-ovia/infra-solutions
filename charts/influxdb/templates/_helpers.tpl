{{- define "influxdb.name" -}}
influxdb
{{- end -}}

{{- define "influxdb.fullname" -}}
{{ include "influxdb.name" . }}-{{ .Release.Name }}
{{- end -}}
