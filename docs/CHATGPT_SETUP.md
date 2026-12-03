# Local ChatGPT plan connection

The optional story and scouting tools can use Sign in with ChatGPT. The app runs OpenAI's local Sign in with ChatGPT SDK in a Node process on loopback. OAuth credentials are encrypted with Windows DPAPI for the current Windows user and are never sent to the React browser or Python backend. Requests run only after an explicit generation action or starting/resuming a job with AI options selected. Generated text remains a draft until you review and accept it.

This integration is intended for this personal local project. OpenAI's DevKit is licensed for noncommercial use; review its license before redistributing or using it commercially. A ChatGPT plan and plan-usage permission are required for plan-powered requests; a ChatGPT login alone may not include that permission.

## Build and launch

Install Node.js 22.12+ and Git if they are not already installed. The default launcher works without a ChatGPT bridge. To explicitly enable the optional bridge, run this from PowerShell:

```powershell
Set-Location 'C:\Users\cheta\Desktop\hockeysim\HockeySim'
.\scripts\build-and-run.ps1 -EnableChatGPT
```

On first run the script downloads and builds the official local ChatGPT SDK, installs any missing app dependencies, creates a protected local bridge key, builds the frontend, applies database migrations, and opens the app. It starts the ChatGPT runtime and backend as hidden local services. Logs are under `.runtime`; run `scripts/stop-services.ps1` to stop the recorded service processes. Later runs reuse the SDK and dependencies and rebuild the frontend.

Open `http://127.0.0.1:8000` if the browser does not open automatically. Go to **Scouting & stories**, choose **Continue with ChatGPT**, complete sign-in, and explicitly allow plan usage in the browser. Once connected, submit an explicit request; results still require commissioner review before entering the local story archive.

The script needs internet access on first run to clone the DevKit and install dependencies. The key file, DevKit checkout, and generated data remain inside ignored `.runtime/` or local data directories; do not commit them.

## Notes

- No OpenAI API key, API billing setup, or ChatGPT.com session scraping is used. Sign in with ChatGPT uses the documented OAuth flow and plan allowance.
- The bridge listens only on `127.0.0.1:8765`; keep it local. The backend and bridge must run under the same Windows account that signed in so DPAPI can decrypt the saved credentials.
- OAuth data is stored under `%LOCALAPPDATA%\CrossoverHockeyLeague\chatgpt` and protected by Windows DPAPI for the current user. Use **Disconnect ChatGPT** in the app to revoke and remove local credentials.
- The app's local safeguard defaults are 1,000 requests and 10,000,000 reserved tokens per league per day. They are configurable in `backend/.env`; ChatGPT account usage and availability remain governed by your account and OpenAI.
- If sign-in or generation fails, inspect `.runtime/backend-error.log` and `.runtime/chatgpt-runtime-error.log`, then stop and restart the local services. The ChatGPT usage page is linked from the AI Studio panel.

Official references: [Sign in with ChatGPT integration guide](https://developers.openai.com/cookbook/articles/sign-in-with-chatgpt), [OpenAI Sign-in with ChatGPT DevKit](https://github.com/openai/sign-in-with-chatgpt-devkit), and its [noncommercial license](https://github.com/openai/sign-in-with-chatgpt-devkit/blob/main/LICENSE).
