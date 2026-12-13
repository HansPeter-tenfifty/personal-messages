const { spawn } = require('node:child_process');
const { accessSync, constants, readFileSync } = require('node:fs');
const { homedir } = require('node:os');
const { join } = require('node:path');

function launchConfig() {
  if (process.platform === 'win32') {
    const data = join(process.env.LOCALAPPDATA, 'WhatsApp Bridge');
    const runtime = readFileSync(join(data, 'runtime-path.txt'), 'utf8').trim();
    return {
      executable: join(runtime, 'python', 'python.exe'),
      args: ['-B', join(runtime, 'whatsapp-mcp-server', 'main.py')],
      env: { ...process.env, WHATSAPP_MESSAGES_DB: join(data, 'store', 'messages.db') },
    };
  }
  return {
    executable: join(homedir(), 'Library', 'Application Support', 'WhatsApp Bridge', 'mcp'),
    args: [],
    env: process.env,
  };
}

try {
  const { executable, args, env } = launchConfig();
  accessSync(executable, constants.X_OK);
  const server = spawn(executable, args, { env, stdio: 'inherit', windowsHide: true });
  server.on('error', () => {
    console.error('Personal Messages could not start its MCP server. Reopen the bridge app and click Start Sync.');
    process.exitCode = 1;
  });
  for (const signal of ['SIGINT', 'SIGTERM']) {
    process.on(signal, () => server.kill(signal));
  }
  server.on('exit', (code) => { process.exitCode = code ?? 1; });
} catch {
  console.error('Open the Personal Messages app and click Start Sync before using this extension.');
  process.exitCode = 1;
}
