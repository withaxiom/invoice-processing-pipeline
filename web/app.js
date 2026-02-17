// Minimal client-side app: extracts text from PDF using PDF.js, falls back to Tesseract OCR,
// then sends the text to a Netlify Function to parse into structured invoice JSON.

const fileInput = document.getElementById('fileInput');
const processBtn = document.getElementById('processBtn');
const output = document.getElementById('output');
const actions = document.getElementById('actions');
const downloadJsonBtn = document.getElementById('downloadJson');

let currentResult = null;
let lastText = '';

fileInput.addEventListener('change', () => {
  processBtn.disabled = !fileInput.files.length;
});

processBtn.addEventListener('click', async () => {
  const file = fileInput.files[0];
  if (!file) return;
  output.textContent = 'Extracting text from PDF...';
  try {
    const text = await extractTextFromPDF(file);
    lastText = text;
    output.textContent = 'Sending text to server for parsing (LLM)...\n(You will see results here when ready)';
    const res = await fetch('/.netlify/functions/parse-invoice', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({text})
    });
    if (!res.ok) {
      const err = await res.text();
      output.textContent = 'Server error: ' + err;
      return;
    }
    const json = await res.json();
    currentResult = json;
    output.textContent = JSON.stringify(json, null, 2);
    actions.style.display = 'block';
  } catch (e) {
    output.textContent = 'Error: ' + e;
  }
});

downloadJsonBtn.addEventListener('click', () => {
  if (!currentResult) return;
  const blob = new Blob([JSON.stringify(currentResult, null, 2)], {type:'application/json'});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = 'invoice.json'; document.body.appendChild(a); a.click(); a.remove();
});

async function extractTextFromPDF(file) {
  // Read file as ArrayBuffer
  const arrayBuffer = await file.arrayBuffer();
  const loadingTask = pdfjsLib.getDocument({data: arrayBuffer});
  const pdf = await loadingTask.promise;
  let fullText = '';
  for (let i=1;i<=pdf.numPages;i++) {
    const page = await pdf.getPage(i);
    const txtContent = await page.getTextContent();
    const pageText = txtContent.items.map(it => it.str).join(' ');
    fullText += pageText + '\n';
  }
  // If little text, fallback to OCR using Tesseract.js
  if (fullText.trim().length < 100) {
    output.textContent = 'Falling back to OCR (Tesseract.js) — this may take a few seconds...';
    // Convert file to image via canvas by rendering first page using PDF.js's render
    const page = await pdf.getPage(1);
    const viewport = page.getViewport({scale: 2});
    const canvas = document.createElement('canvas');
    canvas.width = Math.floor(viewport.width);
    canvas.height = Math.floor(viewport.height);
    const ctx = canvas.getContext('2d');
    await page.render({canvasContext: ctx, viewport}).promise;
    const dataURL = canvas.toDataURL('image/png');
    const { data: { text } } = await Tesseract.recognize(dataURL, 'eng');
    fullText = text;
  }
  return fullText;
}
