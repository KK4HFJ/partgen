# n8n workflows for partgen

Three n8n workflows that put a chat front end on the partgen service. Import them in n8n under **Workflows > Import from file**.

## What each workflow does

**partgen-chat-page.json: "partgen chat page (lab)"**

- `GET /webhook/partgen` serves a small chat web page. It sets a session cookie (`partgen_sid`) and loads earlier messages for that session from Postgres, so a chat continues after the browser is closed. `?new=1` starts a new chat.
- `POST /webhook/partgen/api` takes the message and any attached photos or PDFs. It runs an AI Agent (Anthropic Claude) with Postgres chat memory (table `partgen_chat_histories`) and these tools:
  - `get_schema`: reads the part spec schema from the partgen service
  - `build_part`: builds a part from a spec
  - `check_preview`: calls the "partgen check preview" workflow
  - `slice_part`: calls the "partgen job action" workflow with `action = slice`
  - `queue_print`: calls the "partgen job action" workflow with `action = queue`, which uploads the base and lid to OctoPrint without starting them

  The agent never starts a print. You check the bed and start the print yourself in OctoPrint.

**partgen-job-action.json: "partgen job action"**

An Execute Workflow Trigger with the inputs `job`, `action` and `part`. It calls the partgen service: `POST /jobs/<job>/slice` for `slice`, and `POST /jobs/<job>/print` for `queue`, which uploads the base and lid with `start: false`. The workflow also accepts `start`, which sends `start: true` for one part. The chat page never uses `start`.

**partgen-check-preview.json: "partgen check preview"**

An Execute Workflow Trigger with the inputs `preview_png_url` and `request`. It downloads the preview PNG of a build. Claude vision then compares the image with the user's request and returns a `verdict` that starts with MATCH or MISMATCH, followed by a list of problems.

## Credentials you need

Create these in n8n before you import. After import, select them in each node that uses them.

- **Anthropic API** (`anthropicApi`), named "Anthropic". Used by the chat model and the vision check.
- **HTTP Header Auth** (`httpHeaderAuth`), named "partgen". Set the header name to `Authorization` and the value to `Bearer <PARTGEN_TOKEN>`. Used by every call to the partgen service.
- **Postgres** (`postgres`), named "partgen chat memory". Used for the chat memory and to load the history. The memory node creates the table the first time it runs.

## Import steps

1. Import `partgen-job-action.json` and `partgen-check-preview.json` first. Set their credentials and publish (activate) both.
2. Import `partgen-chat-page.json`.
3. In the tool nodes `check_preview`, `slice_part` and `queue_print`, select the helper workflows again from the list: "partgen check preview" for `check_preview`, and "partgen job action" for the other two. The exported workflow IDs belong to the original instance and will not match yours. The cached names show which file each node expects.
4. Replace `partgen.example.lan` (the partgen service, port 8000) and `n8n.example.lan` (your n8n host, used in the "Redirect after new chat" node) with your own hosts. `octoprint.example.lan` appears in the page header and the agent's system message; change it to your OctoPrint address.
5. Set the credentials in every node that needs one, then publish the chat page.
6. Open `http://<your-n8n-host>/webhook/partgen`.

## Security

The chat page is for a trusted LAN only. It has no login: anyone who can reach the n8n webhook URL can use the agent, run builds and queue files to the printer. Do not expose it to the internet.
