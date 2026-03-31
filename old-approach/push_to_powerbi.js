const fs = require('fs');
const https = require('https');
const path = require('path');
const os = require('os');

const CSV_PATH = path.join(__dirname, 'NVDA.csv');
const WORKSPACE_ID = 'YOUR_WORKSPACE_ID';
const DATASET_NAME = 'NVDA Stock Data';
const TABLE_NAME = 'NVDA_Daily';
const API_BASE = 'api.powerbi.com';

// --- Get access token from pbicli ---
function getToken() {
  const tokenPath = path.join(os.homedir(), '.powerbi-cli', 'accessTokens.json');
  const data = JSON.parse(fs.readFileSync(tokenPath, 'utf8'));
  return data.powerbi.accessToken;
}

// --- HTTP helper ---
function apiCall(method, urlPath, body) {
  return new Promise((resolve, reject) => {
    const bodyStr = body ? JSON.stringify(body) : '';
    const options = {
      hostname: API_BASE,
      path: urlPath,
      method,
      headers: {
        'Authorization': `Bearer ${getToken()}`,
        'Content-Type': 'application/json',
        ...(bodyStr ? { 'Content-Length': Buffer.byteLength(bodyStr) } : {}),
      },
    };

    const req = https.request(options, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => {
        if (res.statusCode >= 400) {
          reject(new Error(`HTTP ${res.statusCode}: ${data}`));
        } else {
          resolve(data ? JSON.parse(data) : {});
        }
      });
    });
    req.on('error', reject);
    if (bodyStr) req.write(bodyStr);
    req.end();
  });
}

// --- 1. Read and aggregate CSV to daily OHLCV ---
console.log('Reading and aggregating CSV to daily data...');
const lines = fs.readFileSync(CSV_PATH, 'utf8').trim().split('\n');
lines.shift(); // remove header

const dailyMap = {};
for (const line of lines) {
  const [datetime, open, high, low, close, volume] = line.split(',');
  const date = datetime.split(' ')[0];
  if (!dailyMap[date]) {
    dailyMap[date] = { date, open: parseFloat(open), high: parseFloat(high), low: parseFloat(low), close: parseFloat(close), volume: parseInt(volume) };
  } else {
    const d = dailyMap[date];
    d.high = Math.max(d.high, parseFloat(high));
    d.low = Math.min(d.low, parseFloat(low));
    d.close = parseFloat(close);
    d.volume += parseInt(volume);
  }
}

const daily = Object.values(dailyMap).sort((a, b) => a.date.localeCompare(b.date));
console.log(`Aggregated to ${daily.length} trading days (${daily[0].date} → ${daily[daily.length-1].date})`);

// Enrich rows
const rows = daily.map((d, i) => {
  const prev = i > 0 ? daily[i - 1] : null;
  return {
    date: new Date(d.date + 'T00:00:00Z').toISOString(),
    open: parseFloat(d.open.toFixed(4)),
    high: parseFloat(d.high.toFixed(4)),
    low: parseFloat(d.low.toFixed(4)),
    close: parseFloat(d.close.toFixed(4)),
    volume: d.volume,
    price_change: prev ? parseFloat((d.close - prev.close).toFixed(4)) : 0,
    price_change_pct: prev ? parseFloat(((d.close - prev.close) / prev.close * 100).toFixed(4)) : 0,
    daily_range: parseFloat((d.high - d.low).toFixed(4)),
  };
});

// --- 2. Create push dataset ---
async function main() {
  console.log('\nCreating Power BI push dataset...');
  const schema = {
    name: DATASET_NAME,
    defaultMode: 'Push',
    tables: [{
      name: TABLE_NAME,
      columns: [
        { name: 'date', dataType: 'DateTime' },
        { name: 'open', dataType: 'Double' },
        { name: 'high', dataType: 'Double' },
        { name: 'low', dataType: 'Double' },
        { name: 'close', dataType: 'Double' },
        { name: 'volume', dataType: 'Int64' },
        { name: 'price_change', dataType: 'Double' },
        { name: 'price_change_pct', dataType: 'Double' },
        { name: 'daily_range', dataType: 'Double' },
      ],
    }],
  };

  const created = await apiCall('POST', `/v1.0/myorg/groups/${WORKSPACE_ID}/datasets`, schema);
  const datasetId = created.id;
  console.log(`Dataset created: ${datasetId}`);

  // --- 3. Push rows in batches of 1000 ---
  console.log(`Pushing ${rows.length} rows in batches...`);
  const BATCH = 1000;
  for (let i = 0; i < rows.length; i += BATCH) {
    const batch = rows.slice(i, i + BATCH);
    await apiCall('POST', `/v1.0/myorg/groups/${WORKSPACE_ID}/datasets/${datasetId}/tables/${TABLE_NAME}/rows`, { rows: batch });
    process.stdout.write(`\rPushed ${Math.min(i + BATCH, rows.length)}/${rows.length} rows`);
  }

  console.log('\n\nDone!');
  console.log('─'.repeat(50));
  console.log(`Workspace : test`);
  console.log(`Dataset ID: ${datasetId}`);
  console.log(`Rows      : ${rows.length} daily trading days`);
  console.log(`Columns   : date, open, high, low, close, volume, price_change, price_change_pct, daily_range`);
  console.log('─'.repeat(50));
  console.log('\nNext steps in Power BI (app.powerbi.com):');
  console.log('1. Go to workspace "test"');
  console.log('2. Click the dataset "NVDA Stock Data"');
  console.log('3. Click "Create report" to auto-generate visuals');
  console.log('   Suggested charts:');
  console.log('   - Line chart: date vs close (price trend)');
  console.log('   - Bar chart: date vs volume');
  console.log('   - Line chart: date vs price_change_pct (daily returns)');
  console.log('   - KPI cards: latest close, max high, min low');
  console.log('   - Area chart: date vs daily_range (volatility)');
}

main().catch(err => {
  console.error('\nError:', err.message);
  process.exit(1);
});
