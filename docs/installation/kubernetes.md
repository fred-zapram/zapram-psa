# Installer sur Kubernetes

> Ces manifestes sont un **point de départ** : ils suivent la même image et les mêmes réglages que
> le compose, mais ne sont pas rejoués par la CI du projet. Adaptez-les à votre cluster (classe de
> stockage, contrôleur d'entrée, gestion des secrets).

Principes :

- **PostgreSQL hors du déploiement** : un service géré ou un opérateur (CloudNativePG, par
  exemple), avec sauvegardes et restauration testées.
- L'application est sans état, sauf `/app/media` : un volume `ReadWriteMany` si vous lancez
  plusieurs réplicas, `ReadWriteOnce` avec un seul.
- Les migrations tournent au démarrage de chaque pod (elles sont idempotentes et Django les
  verrouille par transaction) ; pour plusieurs réplicas, préférez un `Job` de migration avant le
  déploiement et `command` sur gunicorn seul.
- Les tâches planifiées tournent dans **un seul** pod (`replicas: 1`, stratégie `Recreate`).

## Secrets

Un `Secret` dont chaque clé porte le nom de la variable, monté comme dossier et lu par
`PSA_SECRETS_DOSSIER` (rien en variable d'environnement, rien dans les journaux du cluster) :

```sh
kubectl create namespace psa
kubectl -n psa create secret generic psa-secrets \
  --from-file=DJANGO_SECRET_KEY=secrets/DJANGO_SECRET_KEY.txt \
  --from-file=DATABASE_URL=secrets/DATABASE_URL.txt \
  --from-file=OIDC_RP_CLIENT_SECRET=secrets/OIDC_RP_CLIENT_SECRET.txt \
  --from-file=EMAIL_HOST_PASSWORD=secrets/EMAIL_HOST_PASSWORD.txt
kubectl -n psa create configmap psa-config --from-env-file=psa.env   # réglages ordinaires
```

Activez le chiffrement des `Secret` au repos dans le cluster (`EncryptionConfiguration`, de
préférence avec un KMS) : par défaut, etcd les garde seulement encodés. Avec External Secrets,
Sealed Secrets ou Vault, produisez le même `Secret` `psa-secrets`.

## Manifestes

```yaml
apiVersion: v1
kind: PersistentVolumeClaim
metadata: {name: psa-media, namespace: psa}
spec:
  accessModes: [ReadWriteOnce]
  resources: {requests: {storage: 10Gi}}
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: psa, namespace: psa}
spec:
  replicas: 1
  strategy: {type: Recreate}
  selector: {matchLabels: {app: psa}}
  template:
    metadata: {labels: {app: psa}}
    spec:
      securityContext: {runAsUser: 10001, runAsGroup: 10001, fsGroup: 10001, runAsNonRoot: true}
      containers:
        - name: psa
          image: ghcr.io/fred-zapram/zapram-psa:1.0.0     # une version précise
          ports: [{containerPort: 8000}]
          envFrom: [{configMapRef: {name: psa-config}}]
          env:
            - {name: PSA_SECRETS_DOSSIER, value: /run/secrets/psa}
            - {name: DJANGO_MEDIA_ROOT, value: /app/media}
            - {name: GUNICORN_WORKERS, value: "2"}
          volumeMounts:
            - {name: secrets, mountPath: /run/secrets/psa, readOnly: true}
            - {name: media, mountPath: /app/media}
          readinessProbe: {httpGet: {path: /sante/, port: 8000}, periodSeconds: 10}
          livenessProbe: {httpGet: {path: /sante/, port: 8000}, initialDelaySeconds: 60, periodSeconds: 30}
          resources:
            requests: {cpu: 250m, memory: 512Mi}
            limits: {memory: 1Gi}
          securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
        - name: taches
          image: ghcr.io/fred-zapram/zapram-psa:1.0.0
          command: [python, manage.py, psa_planificateur]
          envFrom: [{configMapRef: {name: psa-config}}]
          env:
            - {name: PSA_SECRETS_DOSSIER, value: /run/secrets/psa}
            - {name: DJANGO_MEDIA_ROOT, value: /app/media}
          volumeMounts:
            - {name: secrets, mountPath: /run/secrets/psa, readOnly: true}
            - {name: media, mountPath: /app/media}
          resources:
            requests: {cpu: 50m, memory: 192Mi}
            limits: {memory: 512Mi}
          securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
      volumes:
        - {name: secrets, secret: {secretName: psa-secrets, defaultMode: 0440}}  # lisible par fsGroup 10001
        - {name: media, persistentVolumeClaim: {claimName: psa-media}}
---
apiVersion: v1
kind: Service
metadata: {name: psa, namespace: psa}
spec:
  selector: {app: psa}
  ports: [{port: 80, targetPort: 8000}]
---
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: psa
  namespace: psa
  annotations: {cert-manager.io/cluster-issuer: letsencrypt}
spec:
  tls: [{hosts: [psa.example.com, support.example.com], secretName: psa-tls}]
  rules:
    - host: psa.example.com
      http: {paths: [{path: /, pathType: Prefix, backend: {service: {name: psa, port: {number: 80}}}}]}
    - host: support.example.com
      http: {paths: [{path: /, pathType: Prefix, backend: {service: {name: psa, port: {number: 80}}}}]}
```

Le contrôleur d'entrée doit transmettre `X-Forwarded-Proto` (c'est le cas d'ingress-nginx et de
Traefik). Ajoutez les en-têtes HSTS au niveau de l'Ingress, ou `DJANGO_HSTS_SECONDES=31536000`.

Compte de secours : `kubectl -n psa exec -it deploy/psa -c psa -- python manage.py createsuperuser`.
