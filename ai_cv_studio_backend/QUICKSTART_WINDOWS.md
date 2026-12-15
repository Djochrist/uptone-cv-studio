# Démarrer AI CV Studio Backend sous Windows

## 1. Installer Python

Installe Python 3.11 ou plus récent depuis https://www.python.org/downloads/ puis ouvre PowerShell.

## 2. Extraire le ZIP et ouvrir le dossier

```powershell
cd C:\chemin\vers\ai_cv_studio_backend
```

## 3. Créer l'environnement virtuel

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
```

Si PowerShell bloque l'activation du script, exécute dans la session courante :

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```

## 4. Installer les dépendances et préparer la configuration

```powershell
Copy-Item .env.example .env
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Garde `AUTH_MODE=demo` pour les tests locaux. Le jeton de développement est `local-dev-token`.

## 5. Démarrer le serveur

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Ouvre ensuite :
- Documentation interactive : http://127.0.0.1:8000/docs
- Santé du serveur : http://127.0.0.1:8000/health

## 6. Tester l'API

Dans un autre terminal PowerShell :

```powershell
$headers = @{ Authorization = "Bearer local-dev-token" }
Invoke-RestMethod -Uri "http://127.0.0.1:8000/v1/cv/draft" -Headers $headers
Invoke-RestMethod -Uri "http://127.0.0.1:8000/v1/tools" -Headers $headers
```

## 7. Lancer les tests

Dans le dossier du projet, avec l'environnement virtuel activé :

```powershell
pytest -q
```

Résultat attendu de la version livrée : `9 passed`.

## 8. Connecter Expo sur un téléphone réel

`localhost` sur le téléphone pointe vers le téléphone, pas vers le PC. Utilise l'adresse IP locale du PC, par exemple :

```ts
const API_BASE_URL = "http://192.168.1.20:8000";
```

Remplace l'adresse par celle de ton PC et autorise Python/le port 8000 dans le pare-feu Windows pour le réseau privé uniquement.

Ne publie jamais le mode `demo` sur Internet. Pour les vrais comptes, passe à Supabase Auth et à un hébergement HTTPS.
