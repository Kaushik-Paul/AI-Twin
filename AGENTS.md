# AGENTS.md

Guidance for coding agents working in this repository.

## Project Shape

- AI digital twin for Kaushik Paul.
- `frontend/`: Next.js 16 / React 19 static export (`output: 'export'`).
  - Main chat UI is in `frontend/components/twin.tsx`; markdown rendering in `frontend/components/MarkdownMessage.tsx`; theme controls in `frontend/components/ThemeProvider.tsx` and `frontend/components/ThemeToggle.tsx`; design tokens in `frontend/app/globals.css`.
- `backend/`: Python 3.12 FastAPI app managed with `uv`.
  - `backend/main/server.py` defines the FastAPI routes (`/`, `/health`, `/chat`, `/conversation/{session_id}`).
  - `backend/run.sh` starts the app on AWS Lambda behind the Lambda Web Adapter, which allows streaming. `backend/lambda_handler.py` is the non-streaming Mangum entrypoint used by `terraform/`.
  - `backend/main/chat_agents.py`, `backend/main/context.py`, `backend/main/guardrails.py`, `backend/main/replies.py`, and `backend/main/model_client.py` implement the agent, prompts, input/tool/output guardrails, guarded sentence-by-sentence streaming, and the OpenAI-compatible model client.
  - `backend/main/conversation.py`, `backend/main/resources.py`, `backend/main/email_sender.py`, and `backend/main/constants.py` handle S3/local memory, profile loading, and Mailjet notifications/resume delivery.
  - `backend/data/` holds user-owned profile source files (`resume.pdf`, `linkedin.pdf`, `summary.txt`, `style.txt`, `facts.json`).
- `memory/`: local conversation memory. Keep only `memory/.gitkeep` tracked.
- `scripts/`:
  - `scripts/deploy_frontend.sh`: builds `frontend/`, syncs `frontend/out` to S3, and invalidates the CloudFront cache.
  - `scripts/deploy_backend.sh`: validates backend syntax and packages/updates the AWS Lambda function via `backend/deploy.py`.
  - `scripts/deploy.sh` and `scripts/destroy.sh`: full Terraform-based AWS deploy/destroy workflows.
- `terraform/`: AWS Lambda, API Gateway, S3, CloudFront, and Route53/ACM definitions.

## Git, Small PRs, And Auto-Merge Workflow

- **Prefer small, focused PRs**: split fixes, features, or refactors into small, single-purpose PRs (one logical change per PR) rather than one large PR that is hard to review and follow.
- **Branch from up-to-date `origin/master`** for each PR using a short descriptive branch name (`fix/...`, `feat/...`, `chore/...`, `docs/...`):

```bash
git fetch origin
git checkout -b <type>/<short-slug> origin/master
```

- **Keep commits clean**: stage only files belonging to the current small PR. Do not include unrelated local edits or generated artifacts.
- **Validate first**: run the relevant checks from the Validation Commands section before committing and pushing.
- **Open the PR and automatically merge it into `master`**:

```bash
git push -u origin <branch>
gh pr create --base master --head <branch> --title "<concise title>" --body "<summary and validation>"
gh pr merge --merge --delete-branch
```

- If unrelated unstaged local files prevent `gh pr merge --delete-branch` from switching branches locally, merge with `gh pr merge --merge`, delete the remote branch (`git push origin --delete <branch>`), fetch (`git fetch origin --prune`), and start the next small PR from `origin/master`.
- Verify the PR merged cleanly into `master` before moving to the next PR or deploying.

## Automatic Deployment After Changes

After validating and merging code changes to `master`, automatically deploy the affected AWS targets:

- **Frontend changes** (`frontend/`):

```bash
./scripts/deploy_frontend.sh
```

  - Builds the Next.js static export, syncs `frontend/out` to S3 (`twin-prod-frontend-<account_id>`), resolves the CloudFront distribution from the S3 origin, and creates a `/*` CloudFront cache invalidation.
  - Pass `--wait` to wait for invalidation completion or `--dry-run` to verify AWS targets without deploying.
  - Requires `frontend/.env.production` to exist; never overwrite or strip its `NEXT_PUBLIC_*` keys.

- **Backend changes** (`backend/main/`, `backend/data/`, `backend/lambda_handler.py`, `backend/requirements.txt`, `backend/pyproject.toml`):

```bash
./scripts/deploy_backend.sh
```

  - Verifies Docker, syntax, and the target Lambda function (`twin-prod-api` in `ap-south-1`), builds the `linux/amd64` Python 3.12 package via `backend/deploy.py`, uploads via a temporary S3 bucket, updates Lambda, waits for completion, and cleans up temporary files.
  - Pass `--dry-run` to verify Docker, syntax, and Lambda target without deploying.

- **Both frontend and backend changed**: run both `./scripts/deploy_backend.sh` and `./scripts/deploy_frontend.sh`.
- **Docs-only or deploy-script-only changes**: do not run a production deploy unless requested; verify script edits with `bash -n` and `--dry-run`.
- **Infrastructure / destructive commands still require explicit user confirmation**: do not run `scripts/deploy.sh`, `scripts/destroy.sh`, `terraform apply`, or `terraform destroy` unless the user explicitly asks.
- **Live streaming setup (not in Terraform)**: production is served by the REST API behind `api.ai-chat.pp.ua`, not the HTTP API in `terraform/`. To stream replies, `twin-prod-api` uses handler `run.sh`, the `LambdaAdapterLayerX86` layer, and `AWS_LAMBDA_EXEC_WRAPPER=/opt/bootstrap`, `AWS_LWA_INVOKE_MODE=response_stream`, `AWS_LWA_PORT=8000`; its REST integrations use `response-streaming-invocations` with `responseTransferMode: STREAM`. These must change together: with only one side switched, every request fails. Applying Terraform to `twin-prod-api` would undo the Lambda side.
- **Resource naming note**: `.env` may set `PROJECT_NAME=ai-twin`, while live deployed production resources use the `twin-prod-*` prefix (`twin-prod-api`, `twin-prod-frontend-<account_id>` in `ap-south-1`). Both deploy scripts default to `twin` and support explicit env overrides.
- Do not commit local `.env`, `frontend/.env.production`, Terraform state, `terraform/terraform.tfvars`, or AWS credentials.

## Local Development

From the repository root:

```bash
# Backend
cd backend
uv run uvicorn main.server:app --reload --port 8000
```

```bash
# Frontend
cd frontend
npm install
npm run dev
```

For local frontend development, create `frontend/.env.local`:

```bash
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_CHAT_ENDPOINT_API_KEY=local-dev
NEXT_PUBLIC_HEALTH_ENDPOINT_API_KEY=local-dev
```

For local backend development, configure a root `.env` (see `.env.example`) or shell variables:

- Chat model: `BASE_URL`, `API_KEY`, `MODEL`
- Runtime: `CORS_ORIGINS=http://localhost:3000`, `CHECK_CHAT_API_KEY=false`, `USE_S3=false`
- Mailjet tools (optional locally unless testing email/resume tools): `MAILJET_API_KEY`, `MAILJET_API_SECRET`, `MAILJET_FROM_EMAIL`, `MAILJET_TO_EMAIL`

## Validation Commands

Run the narrowest checks covering your changes before opening a PR:

```bash
# Frontend lint
cd frontend
npm run lint
```

```bash
# Frontend production/static export build
cd frontend
npm run build
```

```bash
# Backend syntax/import sanity (keeps repo free of __pycache__)
cd backend
PYTHONPYCACHEPREFIX=/tmp/ai-twin-pycache uv run python -m compileall -q main lambda_handler.py deploy.py
PYTHONPYCACHEPREFIX=/tmp/ai-twin-pycache uv run python -m unittest discover -s tests -t .
```

```bash
# Deploy scripts check (read-only)
bash -n scripts/deploy_frontend.sh scripts/deploy_backend.sh
./scripts/deploy_frontend.sh --dry-run
./scripts/deploy_backend.sh --dry-run
```

```bash
# Terraform formatting
cd terraform
terraform fmt -recursive
```

Use `terraform validate` only after `terraform init` has been run for the intended backend/workspace.

## Implementation Notes

- Keep backend imports compatible with both local FastAPI execution from `backend/` (`main.server`) and Lambda packaging (`backend.main.server` via `lambda_handler.py`).
- When adding or updating backend dependencies, update both `backend/pyproject.toml` / `backend/uv.lock` and `backend/requirements.txt`, because Docker-based Lambda packaging installs from `requirements.txt`.
- Do not commit generated artifacts such as `backend/lambda-package/`, `backend/lambda-deployment.zip`, `__pycache__/`, `.ruff_cache/`, `frontend/.next/`, or `frontend/out/`.
- The frontend is configured for static export in `frontend/next.config.ts`; avoid adding features that require a Next.js server runtime unless also changing the deployment model.
- Frontend environment variables starting with `NEXT_PUBLIC_` are exposed to the browser. Never put private secrets there.
- API key enforcement differs locally and in production: `CHECK_CHAT_API_KEY` defaults to `false` locally, while production validates `x-api-key` on `/chat`.
- Preserve the current UI pattern: chat-first, compact, theme-token driven CSS variables in `frontend/app/globals.css`, and `lucide-react` icons.
- Keep Terraform variables and outputs consistent with `scripts/deploy.sh` when modifying `terraform/`.

## Agent And Prompt Safety

- Do not invent facts about Kaushik. Update `backend/data/facts.json`, `summary.txt`, `style.txt`, `resume.pdf`, or `linkedin.pdf` only when the user explicitly provides new profile information.
- Keep tool behavior aligned with `backend/main/chat_agents.py` and `backend/main/email_sender.py`: contact capture, visitor messages and unknown-question logging use Mailjet, `backend/main/github_projects.py` lists public repos (1-hour cache), and resume delivery fetches `RESUME_URL` (`backend/main/constants.py`) and sends the PDF via Mailjet.
- If you change prompts in `backend/main/context.py`, review `backend/main/guardrails.py` so the tool limits and output checks stay consistent, and keep profile data out of `ChatPrompt.instructions()` because the output guard blocks replies that quote it.
- Avoid logging secrets, API keys, email credentials, or private user conversation content beyond existing conversation memory behavior.

## General Coding Style

- Match the style of the file you are editing (Python uses 4-space indentation; keep TypeScript/React formatting consistent with nearby components).
- Prefer focused changes over broad refactors.
- Use structured JSON handling for conversation and profile data instead of ad hoc string parsing.
- Keep comments sparse and useful, especially around deployment behavior, prompt logic, and cross-environment path assumptions.
