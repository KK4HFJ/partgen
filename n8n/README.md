# n8n workflows for partgen

Three n8n workflows that put a chat front end on the partgen service, and two optional ones that send you print alerts by Slack or Telegram. Import them in n8n under **Workflows > Import from file**.

## What each workflow does

**partgen-chat-page.json: "partgen chat page (lab)"**

- `GET /webhook/partgen` serves a small chat web page. It sets a session cookie (`partgen_sid`) and loads earlier messages for that session from Postgres, so a chat continues after the browser is closed. `?new=1` starts a new chat. `?new=1&refine=<job id>` (the **Refine in chat** link on Past jobs) starts a new chat that opens with a message naming that job, so the agent loads it and changes only what you ask for.
- `POST /webhook/partgen/api` takes the message and any attached photos or PDFs. It runs an AI Agent (Anthropic Claude) with Postgres chat memory (table `partgen_chat_histories`) and these tools:
  - `get_schema`: reads the part spec schema from the partgen service
  - `build_part`: builds a part from a spec
  - `check_preview`: calls the "partgen check preview" workflow
  - `slice_part`: calls the "partgen job action" workflow with `action = slice`
  - `queue_print`: calls the "partgen job action" workflow with `action = queue`, which uploads every sliced part of the job to OctoPrint without starting them
  - `get_job`: reads a past job's spec from the partgen service (`GET /jobs/<job>/spec`), to refine it; the change is built as a new job with `refined_from` set
  - `printer_status` and `print_job`: read OctoPrint's printer state and current job with a read-only key, to answer "how is the print going?"

  The agent never starts a print. You check the bed and start the print yourself in OctoPrint.

**partgen-job-action.json: "partgen job action"**

An Execute Workflow Trigger with the inputs `job`, `action` and `part`. It calls the partgen service: `POST /jobs/<job>/slice` for `slice`, and `POST /jobs/<job>/print` for `queue`, which uploads every sliced part of the job with `start: false`. Any other action is refused: nothing in these workflows can start a print.

**partgen-check-preview.json: "partgen check preview"**

An Execute Workflow Trigger with the inputs `preview_png_url` and `request`. It downloads the preview PNG of a build. Claude vision then compares the image with the user's request and returns a `verdict` that starts with MATCH or MISMATCH, followed by a list of problems.

**send-message.json: "send message"** (optional, for print alerts)

Sends one plain-text message to you. Other workflows call it with `text`, `from` (a short sender tag) and `silent`. It caps messages at 4000 characters, logs them in the Postgres table `lab_messages` and allows at most 20 per 10 minutes. Two delivery nodes are included:

- **DM you on Slack** (connected): a Slack bot sends you a direct message. Set `YOUR_SLACK_MEMBER_ID` in the node (in Slack: your profile, the "..." menu, **Copy member ID**). `<`, `>` and `&` are escaped, so a message can't @mention anyone or carry a link.
- **Message you on Telegram** (disabled): to use Telegram instead, connect the true output of **Allowed?** to this node, enable it and disable the Slack node. Set `YOUR_TELEGRAM_CHAT_ID`: send your bot any message, then open `https://api.telegram.org/bot<token>/getUpdates` and read `chat.id`. The text goes without a parse mode, so nothing in it is treated as formatting; `silent: true` sends it without a sound.

Its webhook trigger is only for testing from the editor or an MCP client: live calls to it are refused.

**octoprint-events.json: "octoprint events"** (optional, for print alerts)

OctoPrint posts `event=<name>` to `POST /webhook/octoprint-events` when a print starts, finishes, fails, is cancelled, paused or resumed, or the printer reports an error. The workflow reads `/api/job` and `/api/printer` with a **read-only** OctoPrint key, takes PrusaSlicer's time estimate from the end of the G-code, and sends a message through "send message", for example `✅ PrintDone: box_lid.gcode, 41 m (estimate 35 m). Bed is ready to clear.` Finished jobs are added to the Postgres table `print_history` (file, result, actual and estimated seconds, filament). It never controls the printer.

## Credentials you need

Create these in n8n before you import. After import, select them in each node that uses them.

- **Anthropic API** (`anthropicApi`), named "Anthropic". Used by the chat model and the vision check.
- **HTTP Header Auth** (`httpHeaderAuth`), named "partgen". Set the header name to `Authorization` and the value to `Bearer <PARTGEN_TOKEN>`. Used by every call to the partgen service.
- **Postgres** (`postgres`), named "partgen chat memory". Used for the chat memory and to load the history. The memory node creates the table the first time it runs.

For the print alerts, also:

- **Slack API** (`slackApi`), named "slack bot": a bot token (`xoxb-...`) from a Slack app with the `chat:write` and `im:write` scopes. Or, for Telegram, **Telegram API** (`telegramApi`), named "telegram bot": the token @BotFather gives you.
- **HTTP Header Auth**, named "octoprint status (read-only)": header `X-Api-Key`, value an OctoPrint application key for a user that has only the Status and Files (download) permissions.
- **HTTP Header Auth**, named "octoprint events": header `Authorization`, value `Bearer <a long random secret>`. OctoPrint sends the same header with every event.

## Import steps

1. Import `partgen-job-action.json` and `partgen-check-preview.json` first. Set their credentials and publish (activate) both.
2. Import `partgen-chat-page.json`.
3. In the tool nodes `check_preview`, `slice_part` and `queue_print`, select the helper workflows again from the list: "partgen check preview" for `check_preview`, and "partgen job action" for the other two. The exported workflow IDs belong to the original instance and will not match yours. The cached names show which file each node expects.
4. Replace `partgen.example.lan` (the partgen service, port 8000) and `n8n.example.lan` (your n8n host, used in the "Session cookie" node for the redirect after a new chat) with your own hosts. `octoprint.example.lan` appears in the page header, the agent's system message and the `printer_status` and `print_job` tools; change it to your OctoPrint address. In the page header, replace `YOUR_JOBS_INDEX_KEY` in the Past jobs link with the key from the partgen service: `GET /jobs-index-link` (with the bearer token) returns the whole link.
5. Set the credentials in every node that needs one, then publish the chat page.
6. Open `http://<your-n8n-host>/webhook/partgen`.

## Print alerts: setup

1. Import `send-message.json`, set its credentials and the Slack member ID (or switch it to Telegram, see above), and publish it. Test it from the editor with the webhook trigger.
2. Import `octoprint-events.json`. In the **Send message** node, select "send message" from the list. Replace `octoprint.example.lan` in the three OctoPrint nodes with your OctoPrint address. Set the credentials and publish.
3. On the OctoPrint host, put the header in a file only the OctoPrint user can read, so the secret stays out of OctoPrint's config and logs:

   ```
   echo 'Authorization: Bearer <the same secret>' > ~/.octoprint/n8n-events.headers
   chmod 600 ~/.octoprint/n8n-events.headers
   ```

4. Add the subscriptions to OctoPrint's `config.yaml` (`~/.octoprint/config.yaml`), then restart OctoPrint while the printer is idle. The `type` must be `system`:

   ```yaml
   events:
     enabled: true
     subscriptions:
     - event:
       - PrintStarted
       - PrintDone
       - PrintFailed
       - PrintCancelled
       - PrintPaused
       - PrintResumed
       - Error
       type: system
       enabled: true
       command: curl -s -m 10 -H @/home/pi/.octoprint/n8n-events.headers --data-urlencode "event={__eventname}" http://n8n.example.lan/webhook/octoprint-events
   ```

5. Start a short print and check that the "started" message arrives.

## Security

The chat page and the alert webhook are for a trusted LAN only. It has no login: anyone who can reach the n8n webhook URL can use the agent, run builds and queue files to the printer. Do not expose it to the internet.
