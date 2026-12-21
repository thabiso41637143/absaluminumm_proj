// =============================================================================
// ITEM SALES INVOICE — Google Apps Script
//
// HOW TO ADD THIS TO YOUR EXISTING SCRIPT
// ─────────────────────────────────────────
// 1. Open your existing GAS project (the one that handles createQoutation /
//    createInvoice etc.)
// 2. Paste the entire contents of this file at the bottom of your Code.gs
//    (or add it as a new .gs file inside the same project).
// 3. Update the three constants directly below:
//      SUPABASE_URL   — same value as your .env SUPABASE_URL
//      SUPABASE_KEY   — same value as your .env SUPABASE_KEY
//      TEMPLATE_DOC_ID — the Google Doc ID of your sales invoice template
//                        (create one, then copy its ID from the URL)
//      OUTPUT_FOLDER_ID — the Google Drive folder ID where generated docs
//                         will be saved
// 4. Re-deploy the script as a Web App (Deploy → Manage deployments →
//    New deployment → "Execute as: Me", "Who has access: Anyone").
// 5. Copy the new deployment URL and paste it into pages/Item Sales.py
//    as _GAS_SALES_URL (keep &menue=itemsSales&invNumb= at the end).
//
// TEMPLATE PLACEHOLDERS (create these in your Google Doc template)
// ─────────────────────────────────────────────────────────────────
// {{SALE_NUMB}}         e.g.  SAL-2025-001
// {{SALE_DATE}}         e.g.  15 December 2026
// {{CUSTOMER_NAME}}
// {{CUSTOMER_PHONE}}
// {{CUSTOMER_EMAIL}}
// {{CUSTOMER_ADDRESS}}
// {{NOTES}}
// {{ITEMS_TABLE}}       — replaced by a real table of line items
// {{SUB_TOTAL}}         e.g.  R 5,965.02
// {{DISCOUNT_LINE}}     e.g.  Discount (10%): R 596.50   OR blank
// {{TOTAL_AMOUNT}}      e.g.  R 5,368.52
// {{STATUS}}            e.g.  Unpaid
// =============================================================================

var SUPABASE_URL    = "https://YOUR_PROJECT.supabase.co";   // ← replace
var SUPABASE_KEY    = "YOUR_SUPABASE_ANON_KEY";              // ← replace
var TEMPLATE_DOC_ID  = "YOUR_TEMPLATE_DOC_ID";              // ← replace
var OUTPUT_FOLDER_ID = "YOUR_OUTPUT_FOLDER_ID";             // ← replace


// ─────────────────────────────────────────────────────────────────────────────
// ENTRY POINT  — called by doGet() in your existing script
// Add this case inside your existing switch (menue) / if-else chain:
//
//   } else if (menue === "itemsSales") {
//       return itemsSalesHandler(e);
//   }
// ─────────────────────────────────────────────────────────────────────────────
function itemsSalesHandler(e) {
  try {
    var saleNumb = e.parameter.invNumb;
    if (!saleNumb) {
      return jsonResponse({ error: "invNumb parameter is missing" });
    }

    // 1. Fetch sale header
    var sale = fetchSale(saleNumb);
    if (!sale) {
      return jsonResponse({ error: "Sale not found: " + saleNumb });
    }

    // 2. Fetch line items
    var lines = fetchSaleLines(sale.sale_id);

    // 3. Generate the document
    var result = generateSalesDoc(sale, lines);

    // 4. Return links to the app
    return jsonResponse({
      sale_numb: saleNumb,
      sale_doc:  result.docUrl,
      sale_pdf:  result.pdfUrl,
    });

  } catch (err) {
    return jsonResponse({ error: err.toString() });
  }
}


// ─────────────────────────────────────────────────────────────────────────────
// DATA FETCHING
// ─────────────────────────────────────────────────────────────────────────────
function sbGet(path) {
  var resp = UrlFetchApp.fetch(SUPABASE_URL + "/rest/v1/" + path, {
    method:  "GET",
    headers: {
      "apikey":        SUPABASE_KEY,
      "Authorization": "Bearer " + SUPABASE_KEY,
      "Content-Type":  "application/json",
    },
    muteHttpExceptions: true,
  });
  if (resp.getResponseCode() !== 200) {
    throw new Error("Supabase error (" + resp.getResponseCode() + "): " + resp.getContentText());
  }
  return JSON.parse(resp.getContentText());
}

function fetchSale(saleNumb) {
  var rows = sbGet('ItemSales?sale_numb=eq.' + encodeURIComponent(saleNumb) + '&limit=1');
  return rows.length ? rows[0] : null;
}

function fetchSaleLines(saleId) {
  return sbGet('ItemSaleLines?sale_id=eq.' + encodeURIComponent(saleId) + '&order=created_at');
}


// ─────────────────────────────────────────────────────────────────────────────
// DOCUMENT GENERATION
// ─────────────────────────────────────────────────────────────────────────────
function generateSalesDoc(sale, lines) {

  // ── Copy the template ────────────────────────────────────────────────────
  var template = DriveApp.getFileById(TEMPLATE_DOC_ID);
  var folder   = DriveApp.getFolderById(OUTPUT_FOLDER_ID);
  var docName  = "Sales Invoice - " + sale.sale_numb;
  var copy     = template.makeCopy(docName, folder);
  var doc      = DocumentApp.openById(copy.getId());
  var body     = doc.getBody();

  // ── Format helpers ───────────────────────────────────────────────────────
  function fmtDate(iso) {
    if (!iso) return "—";
    var d = new Date(iso);
    var months = ["January","February","March","April","May","June",
                  "July","August","September","October","November","December"];
    return d.getDate() + " " + months[d.getMonth()] + " " + d.getFullYear();
  }

  function fmtMoney(val) {
    var n = parseFloat(val) || 0;
    return "R " + n.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }

  // ── Build the discount line ───────────────────────────────────────────────
  var discountLine = "";
  if (parseFloat(sale.discount_amount) > 0) {
    if (sale.discount_type === "percent") {
      discountLine = "Discount (" + parseFloat(sale.discount_value).toFixed(1) + "%): "
                   + fmtMoney(sale.discount_amount);
    } else {
      discountLine = "Discount: " + fmtMoney(sale.discount_amount);
    }
  }

  // ── Replace simple placeholders ───────────────────────────────────────────
  var replacements = {
    "{{SALE_NUMB}}":        sale.sale_numb         || "—",
    "{{SALE_DATE}}":        fmtDate(sale.sale_date),
    "{{CUSTOMER_NAME}}":    sale.customer_name     || "—",
    "{{CUSTOMER_PHONE}}":   sale.customer_phone    || "—",
    "{{CUSTOMER_EMAIL}}":   sale.customer_email    || "—",
    "{{CUSTOMER_ADDRESS}}": sale.customer_address  || "—",
    "{{NOTES}}":            sale.notes             || "",
    "{{SUB_TOTAL}}":        fmtMoney(sale.sub_total),
    "{{DISCOUNT_LINE}}":    discountLine,
    "{{TOTAL_AMOUNT}}":     fmtMoney(sale.total_amount),
    "{{STATUS}}":           sale.status            || "Unpaid",
  };

  for (var key in replacements) {
    body.replaceText(key, replacements[key]);
  }

  // ── Replace {{ITEMS_TABLE}} with a real table ─────────────────────────────
  // Find the paragraph that contains the placeholder
  var paragraphs = body.getParagraphs();
  var targetPara = null;
  for (var i = 0; i < paragraphs.length; i++) {
    if (paragraphs[i].getText().indexOf("{{ITEMS_TABLE}}") !== -1) {
      targetPara = paragraphs[i];
      break;
    }
  }

  if (targetPara) {
    // Build the table: header row + one row per line item
    var tableData = [["Description", "Unit Price", "Qty", "Total"]];
    for (var j = 0; j < lines.length; j++) {
      var ln = lines[j];
      tableData.push([
        ln.description  || "—",
        fmtMoney(ln.unit_price),
        String(ln.quantity || 1),
        fmtMoney(ln.total_price),
      ]);
    }

    // Insert the table just before the placeholder paragraph
    var parentIdx = body.getChildIndex(targetPara);
    var table     = body.insertTable(parentIdx, tableData);

    // Style the header row (bold, grey background)
    var headerRow = table.getRow(0);
    for (var c = 0; c < 4; c++) {
      var cell = headerRow.getCell(c);
      cell.setBackgroundColor("#d9d9d9");
      cell.getChild(0).asParagraph().editAsText().setBold(true);
    }

    // Style column widths (approximate — Google Docs adjusts automatically)
    table.setColumnWidth(0, 300);  // Description — wide
    table.setColumnWidth(1, 90);   // Unit Price
    table.setColumnWidth(2, 40);   // Qty
    table.setColumnWidth(3, 90);   // Total

    // Remove the placeholder paragraph
    targetPara.removeFromParent();
  }

  // ── Save + export ────────────────────────────────────────────────────────
  doc.saveAndClose();

  var docUrl = "https://docs.google.com/document/d/" + copy.getId() + "/edit";

  // Export as PDF and save alongside the Doc
  var pdfBlob = DriveApp.getFileById(copy.getId()).getAs("application/pdf");
  pdfBlob.setName(docName + ".pdf");
  var pdfFile = folder.createFile(pdfBlob);

  var pdfUrl = "https://drive.google.com/file/d/" + pdfFile.getId() + "/view";

  return { docUrl: docUrl, pdfUrl: pdfUrl };
}


// ─────────────────────────────────────────────────────────────────────────────
// HELPER — consistent JSON response (matches your existing script style)
// ─────────────────────────────────────────────────────────────────────────────
function jsonResponse(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
