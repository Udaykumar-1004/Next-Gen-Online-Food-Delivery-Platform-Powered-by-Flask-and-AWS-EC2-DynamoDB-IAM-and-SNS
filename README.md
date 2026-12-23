# NextGenFood — Local Windows Setup

This package is configured to run from **C:\\NEXTGENFOOD**. It uses paths relative to the project folder, so it can also run from another folder if extracted intact.

## Requirements

- Windows 10 or 11
- Python 3.10+ (Python 3.11 or 3.12 recommended), with the Python Launcher (`py`)
- Node.js 20.19+ or 22.12+ (npm is included)
- Internet access for the first dependency installation

## Install and run

1. Extract the ZIP directly to `C:\\` and make sure the resulting folder is `C:\\NEXTGENFOOD`.
2. Install Python and Node.js if they are not already installed. During Python setup, enable **Add Python to PATH**.
3. Open `C:\\NEXTGENFOOD` in File Explorer and double-click `install_dependencies.bat`. Wait for it to finish. This creates `backend\\.venv`, installs Python packages, copies local `.env` files, and runs `npm install` in the frontend.
4. Double-click `start_all.bat`. It opens separate backend and frontend terminal windows.
5. Open `http://localhost:5173` in your browser. Backend health endpoint: `http://localhost:5000/api/health`.

If Windows reports that Python or Node is not found, install the required runtime, close and reopen File Explorer/Command Prompt, and run the installer again.

## Manual start

Backend (Command Prompt):

```bat
cd /d C:\\NEXTGENFOOD\\backend
.venv\\Scripts\\python.exe app.py
```

Frontend (a second Command Prompt):

```bat
cd /d C:\\NEXTGENFOOD\\frontend
npm run dev
```

## Local data and configuration

- SQLite database: `C:\\NEXTGENFOOD\\backend\\food_delivery.db` (created automatically)
- Backend environment: `backend\\.env`
- Frontend environment: `frontend\\.env`
- Backend API: `http://localhost:5000/api`
- Frontend: `http://localhost:5173`
- AWS SNS is optional. Leave `SNS_TOPIC_ARN` blank to run locally without AWS credentials.

Do not share `.env` files or put real credentials in the project ZIP. Change `JWT_SECRET` before any public deployment.

## Included application scope

The included source implements customer, restaurant-owner, and delivery-partner flows; registration/login; restaurant and menu browsing; cart and Cash on Delivery ordering; restaurant order status updates; delivery partner claiming and delivery completion; SQLite persistence; and optional SNS publishing. Online payments, administrator approval, production security hardening, and live WebSocket notifications are not included.

This is a local development package. Install and run it on the target Windows machine, then test each workflow before treating it as fully verified.
