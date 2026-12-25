# patent_mcp

[日本語](README.md) | English

> This is a translation of the Japanese [README.md](README.md). If the two differ, the Japanese
> version takes precedence. Of the documents under `docs/`, only the API reference has an
> English version ([`docs/api_reference.en.html`](docs/api_reference.en.html)).

An MCP server that provides patent information APIs from patent offices as MCP tools.
Phase 1 makes the domestic patent APIs (information on patent applications) of the Japan Patent
Office (JPO) Patent Information Retrieval API available from Claude Desktop and Claude Code within
an office. Support for the APIs of other patent offices is planned.

The following 15 tools are implemented. Tool descriptions and response messages are in Japanese.

- `get_patent_progress`: patent prosecution history (`app_progress`, Phase 1)
- `get_patent_progress_simple`: simplified prosecution history (`app_progress_simple`, Phase 2).
  Differs from `get_patent_progress` only in that it omits priority claims, the parent application,
  and the divisional application family
- `get_divisional_app_info`: divisional application information (`divisional_app_info`, Phase 2).
  Returns only the parent application and the divisional application family (60 requests per day,
  fewer than most other APIs)
- `get_priority_right_app_info`: priority application information (`priority_right_app_info`,
  Phase 2). Returns only the priority claims (60 requests per day)
- `get_case_number_reference`: patent number cross-reference (`case_number_reference`, Phase 2).
  Looks up the other numbers from any one of the application, publication, or registration number
  (100 requests per day)
- `get_cite_doc_info`: cited document information (`cite_doc_info`, Phase 2).
  Returns only the patent and non-patent literature cited during examination (100 requests per day)
- `get_registration_info`: patent registration information (`registration_info`, Phase 2).
  Returns the right holders, expiry date, annuity payment status, and whether the right has been
  erased (400 requests per day)
- `get_applicant_name`: applicant name (`applicant_attorney_cd`, Phase 2).
  Looks up the name of an applicant or agent from an applicant code (400 requests per day)
- `get_applicant_code`: applicant code (`applicant_attorney`, Phase 2).
  Looks up applicant codes from a name, by exact match (400 requests per day)
- `get_jpp_fixed_address`: J-PlatPat permanent link (`jpp_fixed_address`, Phase 2).
  Returns the URL of the application's page on J-PlatPat (400 requests per day)
- `get_pct_national_phase_application_number`: Japanese application number of a PCT application
  after national phase entry (`pct_national_phase_application_number`, Phase 2). Looks it up from
  the international application number or international publication number (400 requests per day)
- `get_application_documents`: documents filed by the applicant (`app_doc_cont_opinion_amendment`,
  Phase 3). Returns a list of written opinions and written amendments, and their text
  (200 requests per day). The downloaded Zip files are stored in `FILES_DIR` (default:
  `/data/files`) and are not deleted automatically
- `get_dispatched_documents`: documents dispatched by the JPO
  (`app_doc_cont_refusal_reason_decision`, Phase 3). Returns a list of notices of reasons for
  refusal, decisions to grant a patent, decisions of refusal, and decisions of dismissal of
  amendment, and their text (200 requests per day). Files are stored in the same place as for
  `get_application_documents`
- `normalize_patent_number`: normalizes application numbers and other numbers (no API call)
- `get_api_quota_status`: shows the daily limits and remaining requests (no API call)

See [`docs/SPEC.md`](docs/SPEC.md) for the detailed specification, and
[`docs/DECISIONS.md`](docs/DECISIONS.md) for decisions that differ from the specification and for
open questions. [`docs/api_reference.en.html`](docs/api_reference.en.html) lists the tools, the fields
they return, and the code tables (download it and open it in a browser).

---

## 1. Running the server

### 1.1 Preparation

```bash
# Install uv (if it is not installed yet)
curl -LsSf https://astral.sh/uv/install.sh | sh

# After placing the repository on the machine
cd patent_mcp
cp .env.example .env
```

Edit `.env` and set the following variables.

| Variable | Description |
|---|---|
| `JPO_TOKEN_URL` | Token endpoint provided by the JPO |
| `JPO_USERNAME` / `JPO_PASSWORD` | Your credentials for the JPO API |
| `MCP_AUTH_TOKENS` | Bearer tokens for clients on the LAN (comma-separated, one per user) |

> **Note**: Do not add inline comments (`KEY=value # comment`) to the variables in `.env`.
> Docker's `env_file` reads an inline comment as part of the value (see section 1.5 of
> `docs/DECISIONS.md`). Put comments on the line above the variable.

If `MCP_AUTH_TOKENS` is empty, the MCP server starts without authentication (a warning is written
to the startup log). Always issue tokens when several computers in an office access the server, even
on a LAN. You can create a token with, for example, `openssl rand -hex 32`. If you change `.env`
after startup, apply it with `docker compose up -d` (`docker compose restart` does not apply it).

### 1.2 Starting with Docker

```bash
docker compose build
docker compose up -d
docker compose logs -f
```

- Data (request counts and cache) is stored in the named volume `patent_mcp_data` (`/data` in the
  container).
- Health check: `http://<server-ip>:8000/health` (does not go through MCP authentication).
- Restart policy: `restart: unless-stopped`.

### 1.3 Restricting access

With the default settings, other computers on the network can connect to port 8000. Use a firewall
or similar on the computer running the MCP server so that it cannot be reached from outside the
office network. Phase 1 supports only HTTP within a LAN. HTTPS (a reverse proxy such as Caddy) will
be considered in Phase 2.

---

## 2. Connecting from Claude Desktop

Add the following to `claude_desktop_config.json` (this uses `mcp-remote`).

```json
{
  "mcpServers": {
    "patent-mcp": {
      "command": "npx",
      "args": [
        "-y", "mcp-remote", "http://<server-ip>:8000/mcp",
        "--header", "Authorization:${AUTH_HEADER}",
        "--allow-http"
      ],
      "env": { "AUTH_HEADER": "Bearer <token issued to you>" }
    }
  }
}
```

- Replace `<server-ip>` with the IP address of the computer running the MCP server
  (use `localhost` when connecting from the same computer).
- Set `AUTH_HEADER` to `Bearer`, one space, and then the token. On Windows, arguments that contain
  spaces may not be passed correctly, so put the value with the space in `env`, not in `args`.
- After saving the settings, quit Claude Desktop completely and open it again.
- `--allow-http` permits HTTP (non-TLS) connections. The arguments may have changed in the latest
  version of `mcp-remote`; check with `npx -y mcp-remote --help`.
- If you run the server without authentication (`MCP_AUTH_TOKENS` is empty), you can remove the
  `--header` line (not recommended).

### If you cannot connect

If the Claude Desktop log shows `Dynamic Client Registration rejected (HTTP 404)`, the token most
likely does not match `MCP_AUTH_TOKENS` on the server. Check that the token was copied correctly,
that `Bearer` is neither missing nor repeated, and that there is only one space after it.

You can check the token in PowerShell on Windows. Run the lines one at a time, and paste only the
token (without `Bearer`) when prompted.

```powershell
$t = Read-Host "token"
curl.exe -s -m 5 -o NUL -w "%{http_code}" -H "Authorization: Bearer $t" http://<server-ip>:8000/mcp
```

| Output | Meaning |
|---|---|
| `400` | The token is correct (authentication passed). Check how the settings file is written |
| `401` | The token is wrong |
| `000` | The server could not be reached. Check the IP address, the server, and the firewall |

## 3. Connecting from Claude Code

```bash
claude mcp add --transport http patent-mcp http://<server-ip>:8000/mcp \
  --header "Authorization: Bearer <token issued to you>"
```

---

## 4. Development and testing

```bash
uv sync
uv run pytest
```

- The tests never call the real JPO API (HTTP traffic is mocked with `respx`, as required by
  `CLAUDE.md`).
- The tests for `numbers.py` (number normalization) cover all the tables in section 4 of
  `docs/SPEC.md`.
- The tests for `client.py` cover these scenarios: success, 107 (no data), 203 (daily limit
  exceeded), 401+210 (invalid token, then a new token is obtained), 429+303, 500+999, 504+302, and
  communication errors.

To run the server locally:

```bash
uv run patent_mcp
```

---

## 5. Operational notes

- **Request limits**: `app_progress` is limited to 800 requests per day, shared by the whole office.
  Once the limit is reached, `get_patent_progress` returns an error without calling the API.
  `get_api_quota_status` shows today's usage, the limit, and the remaining count last returned by
  the API.
- **Cache**: Results for the same application number are cached for 24 hours by default (change this
  with `CACHE_TTL_HOURS`). Specify `force_refresh=true` when you need the latest information.
- **Logs**: The MCP server log records who looked up which application number, using an anonymous
  user ID (`user1`, `user2`, ... assigned to each token in `MCP_AUTH_TOKENS`). The tokens themselves
  are never logged.
- **Testing against the real API**: This consumes requests, so always get the user's approval first
  (task 12 in section 8 of `docs/SPEC.md`).

---

## 6. Phase 2 and later

Phase 1 covers only the prosecution history API (`app_progress`). The JSON APIs, such as the
simplified prosecution history and divisional application information, belong to Phase 2, and the
APIs that return XML in a Zip file belong to Phase 3. In Phase 3, the documents filed by the
applicant and the documents dispatched by the JPO are implemented. The API dedicated to notices of
reasons for refusal is out of scope because it overlaps with the dispatched documents. See section
11 of `docs/SPEC.md`. The order of further work is decided by the user.

---

## 7. License, sources, and disclaimer

### License

The source code in this repository is released under the [MIT License](LICENSE).

### Data originating from the JPO

The following were created from materials published by the JPO and are not covered by the MIT
License. When using them, follow the terms of use of the JPO, which is the source.

- `src/patent_mcp/data/document_codes.csv` / `document_codes.sqlite`: intermediate document codes
  extracted and formatted from JPO code tables (Chapter III code tables C0840 and C0860, and
  application master code table 01640)
- Code tables in `src/patent_mcp/codes.py`: based on the code tables of the Patent Information
  Retrieval API
- Response schemas in `docs/openapi/`, and the field definitions and code tables in
  `docs/JSON項目定義.md`, `docs/api_reference.html`, and `docs/api_reference.en.html`: based on the specification of the Patent
  Information Retrieval API
- DTDs and XML tag specifications in `docs/xml_spec/`: unmodified copies of materials published by
  the JPO for written opinions, written amendments, and dispatched documents (notices of reasons for
  refusal, decisions, and so on)
- PDF files directly under `docs/` (API list and master code tables): unmodified copies of JPO
  materials

### Disclaimer

- This software is an unofficial tool developed by an individual and is not affiliated with the JPO.
- To use the Patent Information Retrieval API, you must register with the JPO and obtain your own
  credentials. Follow the conditions set by the JPO, including the daily request limits.
- The accuracy of the retrieved information is not guaranteed. Check official sources such as
  J-PlatPat before making important decisions.

### Contributions

Pull requests and issues are not accepted.
