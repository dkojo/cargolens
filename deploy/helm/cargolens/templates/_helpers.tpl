{{- define "cargolens.image" -}}
{{ .Values.image.repository }}@{{ required "image.digest is set by CI" .Values.image.digest }}
{{- end }}

{{- define "cargolens.env" -}}
- { name: CARGOLENS_ENV, value: production }
- { name: CARGOLENS_TRUST_PROXY, value: "1" }
- { name: CARGOLENS_SIMULATION, value: "1" }
- { name: CARGOLENS_APP_DIR, value: /srv/app }
- { name: AWS_REGION, value: {{ .Values.awsRegion | quote }} }
- { name: CARGOLENS_RISK_MODEL, value: {{ .Values.riskModel.version | quote }} }
{{- end }}

{{- /* CARGOLENS_DATABASE_URL, CARGOLENS_SECRET, CARGOLENS_BUNDLE_URI, CARGOLENS_BUNDLE_BUCKET_OWNER, CARGOLENS_DEMO_PASSWORDS */ -}}
{{- define "cargolens.envFrom" -}}
- secretRef: { name: cargolens }
{{- end }}

{{- /* Fetch the bundle from S3 and verify it against the pinned checksum before reading anything in it */ -}}
{{- define "cargolens.loadArgs" -}}
- -m
- cargolens.api.loader
- $(CARGOLENS_BUNDLE_URI)
- --sha256
- {{ required "bundle.sha256 pins the data bundle" .Values.bundle.sha256 | quote }}
{{- end }}

{{- /* Add the pinned risk release (if any) beside the baseline scores */ -}}
{{- define "cargolens.releaseArgs" -}}
{{- if .Values.riskModel.version }}
- --release-version
- {{ .Values.riskModel.version | quote }}
- --release-sha256
- {{ required "riskModel.sha256 pins the risk release" .Values.riskModel.sha256 | quote }}
{{- end }}
{{- end }}

{{- define "cargolens.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: { drop: [ALL] }
{{- end }}

{{- define "cargolens.podSecurity" -}}
runAsNonRoot: true
runAsUser: 10001
runAsGroup: 10001
seccompProfile: { type: RuntimeDefault }
{{- end }}

{{- /* App pods only on Karpenter's nodes, never the platform's system nodes (same rule as dkmwebapp) */ -}}
{{- define "cargolens.karpenterOnly" -}}
nodeAffinity:
  requiredDuringSchedulingIgnoredDuringExecution:
    nodeSelectorTerms:
      - matchExpressions:
          - { key: karpenter.sh/nodepool, operator: Exists }
          - { key: kubernetes.io/arch, operator: In, values: [amd64] }   # CI builds and scans amd64 only; the pool also has Graviton
{{- end }}

{{- define "cargolens.volumeMounts" -}}
- { name: app, mountPath: /srv/app }
- { name: tmp, mountPath: /tmp }
{{- end }}
