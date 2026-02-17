// Netlify Function: receives { text } and returns parsed invoice using an LLM (Ollama local or Claude remote)
// Simple validation is applied and flags are returned with the invoice object.

const fetch = global.fetch || require('node-fetch');

const buildPrompt = (text) => {
  const schema = {
    vendor_name: 'string', vendor_address: 'string', invoice_number: 'string', invoice_date: 'YYYY-MM-DD', due_date: 'YYYY-MM-DD', payment_terms: 'string', line_items: [{description: 'string', quantity: 'number', unit_price: 'number', total: 'number'}], subtotal: 'number', tax: 'number', total: 'number', currency: 'string'
  };
  return `You are an invoice parsing assistant. Return a single valid JSON object and nothing else that matches this schema:\n${JSON.stringify(schema, null, 2)}\n\nInvoice text:\n-----BEGIN INVOICE TEXT-----\n${text}\n-----END INVOICE TEXT-----\n\nRules:\n- Dates: use ISO format YYYY-MM-DD where possible.\n- Numbers: provide numeric values only.\n- If a field cannot be found, set it to null.`;
};

const extractJson = (s) => {
  const idx = s.indexOf('{');
  if (idx === -1) throw new Error('No JSON in LLM response');
  let stack = 0; let start = -1;
  for (let i=0;i<s.length;i++){
    if (s[i]==='{') { if (start===-1) start=i; stack++; }
    else if (s[i]==='}') { stack--; if (stack===0) { return JSON.parse(s.slice(start,i+1)); }}
  }
  throw new Error('Could not parse JSON from LLM response');
};

const validate = (data) => {
  const flags = [];
  const required = ['vendor_name','invoice_number','invoice_date','due_date','line_items','subtotal','total'];
  required.forEach(f => { if (!data[f]) flags.push(`Missing required field: ${f}`); });
  // validate math
  try {
    let lineSum = 0;
    (data.line_items || []).forEach(li => { const t = Number(li.total || 0); lineSum += t; });
    const subtotal = Number(data.subtotal || 0);
    const tax = Number(data.tax || 0);
    const total = Number(data.total || 0);
    if (Math.abs(lineSum - subtotal) > 0.5) flags.push(`Line items sum (${lineSum}) does not match subtotal (${subtotal})`);
    if (Math.abs((subtotal + tax) - total) > 0.5) flags.push(`Subtotal + tax (${subtotal+tax}) does not match total (${total})`);
  } catch (e) { flags.push('Numeric validation error: '+e.message); }
  return flags;
};

exports.handler = async function(event) {
  if (event.httpMethod !== 'POST') return { statusCode: 405, body: 'Only POST allowed' };
  let body = {};
  try { body = JSON.parse(event.body); } catch(e){ return { statusCode:400, body:'Invalid JSON' }; }
  const text = body.text || '';
  if (!text) return { statusCode:400, body:'Missing text in body' };

  const provider = process.env.LLM_PROVIDER || 'ollama';
  const prompt = buildPrompt(text);

  try {
    let llmRespText = '';
    if (provider === 'ollama') {
      const url = process.env.OLLAMA_URL || 'http://localhost:11434/api/generate';
      const model = process.env.OLLAMA_MODEL || 'qwen-3';
      const r = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({model, prompt, max_tokens:1500})});
      if (!r.ok) throw new Error(`Ollama error ${r.status}`);
      llmRespText = await r.text();
    } else if (provider === 'claude') {
      const key = process.env.CLAUDE_API_KEY;
      if (!key) return { statusCode:500, body:'CLAUDE_API_KEY not set' };
      const r = await fetch('https://api.anthropic.com/v1/complete', {method:'POST', headers:{'x-api-key':key,'Content-Type':'application/json'}, body: JSON.stringify({model: process.env.CLAUDE_MODEL || 'claude-2', prompt, max_tokens:800, temperature:0})});
      if (!r.ok) throw new Error(`Claude error ${r.status}`);
      llmRespText = await r.text();
    } else {
      return { statusCode:400, body: 'Unsupported provider' };
    }

    const invoice = extractJson(llmRespText);
    const flags = validate(invoice);
    return { statusCode: 200, body: JSON.stringify({ invoice, flags }), headers: { 'Content-Type': 'application/json' } };
  } catch (e) {
    return { statusCode:500, body: String(e.message || e) };
  }
};
