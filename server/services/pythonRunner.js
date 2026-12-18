/**
 * Python child-process runner.
 *
 * Spawns a Python script via `uv run python <script>`, sends JSON on stdin,
 * reads JSON from stdout.
 *
 * Two modes:
 *   runPython()            — buffers all stdout, resolves with parsed JSON (blocking)
 *   streamPython()         — calls onLine(parsedObj) for each stdout line (streaming)
 */

const { spawn } = require("child_process");
const { createInterface } = require("node:readline");
const path = require("path");

// Project root is two levels above /server/services/
const PROJECT_ROOT = path.resolve(__dirname, "..", "..");

function watchDiagnostics(proc) {
  // Only forward formatted diagnostics. Never forward provider messages or tokens.
  const flight = /^\[flight\] (?:route=[A-Z]{3}(?:,[A-Z]{3})*->[A-Z]{3}(?:,[A-Z]{3})* date=\d{4}-\d{2}-\d{2} adults=[1-9] class=[1-4] type=2|rows=\d+|rejected=[a-z_]+ count=\d+|status=(?:failed|completed|empty) reason=\w{1,64} options=\d+ elapsed=\d+\.\d+s)$/;
  const quota = /^\[itinerary\] groq tokens=(?:\d+|-) requests=(?:\d+|-) wait=\d+\.\d+s$/;
  const timing = /^(?:\[itinerary\] day=\d+\/\d+ attempt=[12]|\[summary\]) (?:http_status=[45]\d\d|status=started|status=(?:completed|timeout|failed|fallback) elapsed=\d+\.\d+s(?: error=\w+)?)$/;
  createInterface({ input: proc.stderr }).on("line", line => {
    if (timing.test(line) || quota.test(line) || flight.test(line)) console.info("[worker %d] %s", proc.pid, line);
  });
}

/**
 * Normalize a Windows path for use as a CLI argument to uv/python.
 * Converts backslashes to forward slashes to avoid double-escaping issues
 * when Node passes paths to child_process.spawn on Windows.
 */
function normalizePath(p) {
  return p.replace(/\\/g, "/");
}

/**
 * Run a Python script and return its parsed JSON output (blocking mode).
 *
 * @param {string} scriptName  - filename relative to PROJECT_ROOT (e.g. "run_agent.py")
 * @param {object} inputData   - JSON-serialisable object sent to stdin
 * @param {number} [timeoutMs] - kill the process after this many ms (default: 5 min)
 * @returns {Promise<object>}
 */
function runPython(scriptName, inputData, timeoutMs = 5 * 60 * 1000) {
  return new Promise((resolve, reject) => {
    const scriptPath = normalizePath(path.join(PROJECT_ROOT, scriptName));

    const proc = spawn("uv", ["run", "python", scriptPath], {
      cwd: normalizePath(PROJECT_ROOT),
      env: { ...process.env },
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
    });

    let stdout = "";

    let finished = false;

    const timer = setTimeout(() => {
      if (!finished) {
        finished = true;
        proc.kill("SIGTERM");
        reject(new Error(`Python script ${scriptName} timed out after ${timeoutMs / 1000}s`));
      }
    }, timeoutMs);

    proc.stdout.on("data", (chunk) => {
      stdout += chunk.toString();
    });

    watchDiagnostics(proc);

    proc.on("error", (err) => {
      if (!finished) {
        finished = true;
        clearTimeout(timer);
        reject(new Error(`Failed to spawn Python: ${err.message}`));
      }
    });

    proc.on("close", (code) => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);

      if (code !== 0 && !stdout.trim()) {
        return reject(
          new Error(
            `Python script ${scriptName} exited with code ${code}`
          )
        );
      }

      try {
        const trimmed = stdout.trim();
        let result;
        try {
          result = JSON.parse(trimmed);
        } catch (firstErr) {
          const firstBrace = trimmed.indexOf("{");
          const lastBrace = trimmed.lastIndexOf("}");
          if (firstBrace !== -1 && lastBrace !== -1 && lastBrace > firstBrace) {
            result = JSON.parse(trimmed.slice(firstBrace, lastBrace + 1));
          } else {
            throw firstErr;
          }
        }
        resolve(result);
      } catch (parseErr) {
        reject(
          new Error(
            `Invalid JSON from ${scriptName}`
          )
        );
      }
    });

    // Write the input and close stdin
    proc.stdin.write(JSON.stringify(inputData));
    proc.stdin.end();
  });
}

/**
 * Spawn a Python script in streaming mode.
 *
 * Each line of stdout is expected to be a JSON object (newline-delimited JSON).
 * onLine(parsedObj) is called for every complete line received.
 * Returns a handle with .kill() to terminate the process early (e.g. on client disconnect).
 *
 * @param {string}   scriptName  - filename relative to PROJECT_ROOT
 * @param {object}   inputData   - JSON-serialisable object sent to stdin
 * @param {Function} onLine      - called with each parsed JSON object from stdout
 * @param {Function} onError     - called if spawn fails or process exits badly
 * @param {Function} onClose     - called when process exits cleanly
 * @param {number}   [timeoutMs] - kill after this many ms (default: 10 min)
 * @returns {{ kill: Function }}
 */
function streamPython(
  scriptName,
  inputData,
  { onLine, onError, onClose },
  timeoutMs = 10 * 60 * 1000
) {
  const scriptPath = normalizePath(path.join(PROJECT_ROOT, scriptName));

  const proc = spawn("uv", ["run", "python", scriptPath], {
    cwd: normalizePath(PROJECT_ROOT),
    env: { ...process.env },
    stdio: ["pipe", "pipe", "pipe"],
    windowsHide: true,
  });

  let finished = false;
  let lineBuffer = "";

  const timer = setTimeout(() => {
    if (!finished) {
      finished = true;
      proc.kill("SIGTERM");
      onError(new Error(`Python script ${scriptName} timed out after ${timeoutMs / 1000}s`));
    }
  }, timeoutMs);

  proc.stdout.on("data", (chunk) => {
    // Accumulate data and split on newlines — handles partial chunks
    lineBuffer += chunk.toString();
    const lines = lineBuffer.split("\n");

    // All but the last element are complete lines
    lineBuffer = lines.pop();

    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      try {
        const parsed = JSON.parse(trimmed);
        onLine(parsed);
      } catch {
        // Non-JSON line from Python (e.g. debug prints) — ignore silently
        console.warn("[pythonRunner] Invalid response line");
      }
    }
  });

  watchDiagnostics(proc);

  proc.on("error", (err) => {
    if (!finished) {
      finished = true;
      clearTimeout(timer);
      onError(new Error(`Failed to spawn Python: ${err.message}`));
    }
  });

  proc.on("close", (code) => {
    if (finished) return;
    finished = true;
    clearTimeout(timer);

    // Flush any remaining buffered line
    if (lineBuffer.trim()) {
      try {
        onLine(JSON.parse(lineBuffer.trim()));
      } catch {
        /* ignore */
      }
    }

    if (code !== 0) {
      onError(new Error(`Python script ${scriptName} exited with code ${code}`));
    } else {
      onClose();
    }
  });

  proc.stdin.write(JSON.stringify(inputData));
  proc.stdin.end();

  return {
    kill: () => {
      if (!finished) {
        finished = true;
        clearTimeout(timer);
        proc.kill("SIGTERM");
      }
    },
  };
}

/**
 * Run the travel agent (blocking — returns when fully done).
 */
async function runTravelAgent({ message, threadId, groqApiKey, databaseUrl, resume, checkpointId }) {
  return runPython("run_agent.py", {
    message,
    thread_id: threadId || null,
    groq_api_key: groqApiKey || null,
    database_url: databaseUrl || null,
    stream: false, resume, checkpoint_id: checkpointId,
  });
}

/**
 * Run the travel agent in streaming mode.
 *
 * @param {object}   params
 * @param {string}   params.message
 * @param {string}   [params.threadId]
 * @param {string}   [params.groqApiKey]
 * @param {string}   [params.databaseUrl]
 * @param {Function} params.onLine   - called with each parsed JSON progress event
 * @param {Function} params.onError  - called on spawn error or timeout
 * @param {Function} params.onClose  - called when Python process exits cleanly
 * @returns {{ kill: Function }}
 */
function streamTravelAgent({ message, threadId, groqApiKey, databaseUrl, resume, checkpointId, onLine, onError, onClose }) {
  return streamPython(
    "run_agent.py",
    {
      message,
      thread_id: threadId || null,
      groq_api_key: groqApiKey || null,
      database_url: databaseUrl || null,
      stream: true, resume, checkpoint_id: checkpointId,
    },
    { onLine, onError, onClose }
  );
}

/**
 * Check a Groq API key.
 */
async function checkGroqKey(key) {
  return runPython("check_config.py", { action: "check_groq", key }, 15000);
}

/**
 * Check a database URL.
 */
async function checkDatabaseUrl(url) {
  return runPython("check_config.py", { action: "check_db", url }, 15000);
}

/**
 * Get credential status.
 */
async function getCredentialStatus(groqApiKey, databaseUrl) {
  return runPython(
    "check_config.py",
    { action: "status", groq_api_key: groqApiKey || null, database_url: databaseUrl || null },
    10000
  );
}

/**
 * Get cache status.
 */
async function getCacheStatus() {
  return runPython("check_config.py", { action: "cache_status" }, 10000);
}

module.exports = {
  runPython,
  streamPython,
  runTravelAgent,
  streamTravelAgent,
  checkGroqKey,
  checkDatabaseUrl,
  getCredentialStatus,
  getCacheStatus,
};
