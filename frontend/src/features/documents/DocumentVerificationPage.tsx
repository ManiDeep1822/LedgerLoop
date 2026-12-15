import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/services/api";
import { StatusBadge } from "@/components/shared/StatusBadge";

interface EditableLine {
  line_ref: string;
  description: string;
  qty: number;
  unit_price_paise: number;
  tax_paise: number;
}

export function DocumentVerificationPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [zoom, setZoom] = useState(100);
  const [vendorId, setVendorId] = useState("");
  const [poId, setPoId] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [invoiceDate, setInvoiceDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [dueDate, setDueDate] = useState(() =>
    new Date(Date.now() + 30 * 86400 * 1000).toISOString().slice(0, 10)
  );
  const [noteType, setNoteType] = useState("standard");
  const [lines, setLines] = useState<EditableLine[]>([
    { line_ref: "10", description: "Extracted line item", qty: 1, unit_price_paise: 10000, tax_paise: 0 },
  ]);

  const { data, isLoading } = useQuery({
    queryKey: ["document", id],
    queryFn: ({ signal }) => api.getDocument(id, signal),
    enabled: Boolean(id),
  });
  const { data: vendorsData } = useQuery({
    queryKey: ["vendors", "active"],
    queryFn: ({ signal }) => api.listVendors({ status: "active" }, signal),
  });
  const { data: posData } = useQuery({
    queryKey: ["purchase-orders", ""],
    queryFn: ({ signal }) => api.listPurchaseOrders({}, signal),
  });

  useEffect(() => {
    if (!data?.document) return;
    const ext = (data.document.extracted_json ?? {}) as Record<string, unknown>;
    if (ext.invoice_number) setInvoiceNumber(String(ext.invoice_number));
    if (ext.invoice_date && /^\d{4}-\d{2}-\d{2}/.test(String(ext.invoice_date))) {
      setInvoiceDate(String(ext.invoice_date).slice(0, 10));
    }
    if (ext.due_date && /^\d{4}-\d{2}-\d{2}/.test(String(ext.due_date))) {
      setDueDate(String(ext.due_date).slice(0, 10));
    }
    const extItems = Array.isArray(ext.items) ? (ext.items as Array<Record<string, unknown>>) : [];
    if (extItems.length > 0) {
      setLines(
        extItems.map((it, idx) => ({
          line_ref: String(it.line_ref ?? `${(idx + 1) * 10}`),
          description: String(it.description ?? "Line item"),
          qty: Number(it.qty ?? 1),
          unit_price_paise: Number(it.unit_price_paise ?? 0),
          tax_paise: Number(it.tax_paise ?? 0),
        }))
      );
    } else if (ext.total_paise && Number(ext.total_paise) > 0) {
      const taxP = Number(ext.tax_paise ?? 0);
      const subP = Math.max(100, Number(ext.total_paise) - taxP);
      setLines([
        {
          line_ref: "10",
          description: "Extracted invoice total",
          qty: 1,
          unit_price_paise: subP,
          tax_paise: taxP,
        },
      ]);
    }
  }, [data]);

  const verifyMutation = useMutation({
    mutationFn: () =>
      api.verifyDocument(id, {
        vendor_id: vendorId || String(vendorsData?.items?.[0]?.id ?? ""),
        po_id: poId || null,
        invoice_number: invoiceNumber.trim(),
        invoice_date: new Date(`${invoiceDate}T00:00:00Z`).toISOString(),
        due_date: new Date(`${dueDate}T00:00:00Z`).toISOString(),
        note_type: noteType,
        items: lines,
      }),
    onSuccess: (res) => {
      toast.success("Document verified and invoice created");
      queryClient.invalidateQueries({ queryKey: ["document", id] });
      queryClient.invalidateQueries({ queryKey: ["invoices"] });
      queryClient.invalidateQueries({ queryKey: ["exceptions"] });
      if (res.exception_case_id) {
        navigate(`/exceptions/${res.exception_case_id}`);
      } else {
        navigate(`/invoices/${res.invoice_id}`);
      }
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const retryMutation = useMutation({
    mutationFn: () => api.retryDocument(id),
    onSuccess: () => {
      toast.success("Extraction job retried");
      queryClient.invalidateQueries({ queryKey: ["document", id] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  if (isLoading || !data) {
    return <div className="h-64 animate-pulse rounded-lg bg-[#F1F5F9]" />;
  }

  const doc = data.document;
  const extracted = (doc.extracted_json ?? {}) as Record<string, unknown>;
  const findings = (doc.validation_findings_json ?? []) as Array<Record<string, unknown>>;
  const isQuarantined = doc.scan_status === "quarantined" || doc.pipeline_status === "quarantined";
  const isCompleted = doc.pipeline_status === "completed";
  const vendors = vendorsData?.items ?? [];
  const pos = posData?.items ?? [];
  const contentUrl = `/api/v1/documents/${encodeURIComponent(id)}/content`;

  return (
    <div className="flex flex-col gap-4 lg:h-full lg:min-h-0">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <Link to="/inbox/documents" className="text-xs font-medium text-[#0F766E] hover:underline">
            ← Back to Document Inbox
          </Link>
          <h1 className="mt-1 text-xl font-semibold tracking-tight text-[#0F172A]">
            {String(doc.filename)}
          </h1>
          <p className="text-xs text-[#64748B]">
            Method: {String(doc.extraction_method)}
            {doc.extraction_confidence != null
              ? ` · Confidence: ${Math.round(Number(doc.extraction_confidence) * 100)}%`
              : ""}
            {extracted.page_count ? ` · Pages: ${String(extracted.page_count)}` : ""}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge
            value={isQuarantined ? "escalated" : isCompleted ? "resolved" : "awaiting_information"}
            label={String(doc.pipeline_status)}
          />
          {!isQuarantined && !isCompleted && (
            <button
              type="button"
              onClick={() => retryMutation.mutate()}
              className="h-8 rounded border border-[#E2E8F0] bg-white px-2.5 text-xs font-medium text-[#0F172A]"
            >
              Re-run extraction
            </button>
          )}
        </div>
      </div>

      {/* Main 2-pane workspace: Left preview, Right extracted fields */}
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Left: Document preview with zoom */}
        <section className="flex min-h-[320px] flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
          <div className="flex items-center justify-between border-b border-[#E2E8F0] px-3 py-2 text-xs">
            <span className="font-semibold text-[#0F172A]">Document Preview</span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setZoom((z) => Math.max(50, z - 25))}
                className="rounded border border-[#E2E8F0] px-2 py-0.5"
              >
                -
              </button>
              <span className="tabular-nums text-[#475569]">{zoom}%</span>
              <button
                type="button"
                onClick={() => setZoom((z) => Math.min(200, z + 25))}
                className="rounded border border-[#E2E8F0] px-2 py-0.5"
              >
                +
              </button>
            </div>
          </div>
          <div className="min-h-0 flex-1 overflow-auto bg-[#F8FAFC] p-3">
            {isQuarantined ? (
              <div className="rounded border border-[#FECACA] bg-[#FEF2F2] p-4 text-xs text-[#B91C1C]">
                Preview blocked: document was quarantined by malware scanning.
              </div>
            ) : doc.content_type === "application/pdf" ? (
              <iframe
                title="PDF preview"
                src={contentUrl}
                style={{ transform: `scale(${zoom / 100})`, transformOrigin: "top left" }}
                className="h-[520px] w-full rounded border border-[#E2E8F0] bg-white"
              />
            ) : doc.content_type === "image/png" || doc.content_type === "image/jpeg" ? (
              <img
                src={contentUrl}
                alt={String(doc.filename)}
                style={{ width: `${zoom}%` }}
                className="max-w-none rounded border border-[#E2E8F0]"
              />
            ) : (
              <pre className="whitespace-pre-wrap rounded border border-[#E2E8F0] bg-white p-3 font-mono text-xs text-[#0F172A]">
                {String(extracted.raw_text_preview ?? "No text preview available.")}
              </pre>
            )}
          </div>
        </section>

        {/* Right: Extracted invoice fields & editable line-item table */}
        <section className="flex min-h-0 flex-col overflow-auto rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px] space-y-4">
          <h2 className="text-sm font-semibold text-[#0F172A]">Extracted Invoice Fields</h2>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-[#475569]">Vendor</label>
              <select
                value={vendorId || String(vendors[0]?.id ?? "")}
                onChange={(e) => setVendorId(e.target.value)}
                disabled={isCompleted || isQuarantined}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5"
              >
                {vendors.map((v) => (
                  <option key={String(v.id)} value={String(v.id)}>
                    {String(v.name)}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[#475569]">Purchase Order</label>
              <select
                value={poId}
                onChange={(e) => setPoId(e.target.value)}
                disabled={isCompleted || isQuarantined}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5"
              >
                <option value="">No PO linked</option>
                {pos.map((p) => (
                  <option key={String(p.id)} value={String(p.id)}>
                    {String(p.po_number)}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[#475569]">
                Invoice Number {!invoiceNumber && <span className="text-[#B91C1C]">*required</span>}
              </label>
              <input
                type="text"
                required
                value={invoiceNumber}
                onChange={(e) => setInvoiceNumber(e.target.value)}
                disabled={isCompleted || isQuarantined}
                placeholder="Enter extracted invoice number"
                className={`mt-1 h-9 w-full rounded-md border px-2.5 ${
                  !invoiceNumber ? "border-[#F59E0B] bg-[#FFFBEB]" : "border-[#E2E8F0]"
                }`}
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#475569]">Document Type</label>
              <select
                value={noteType}
                onChange={(e) => setNoteType(e.target.value)}
                disabled={isCompleted || isQuarantined}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5"
              >
                <option value="standard">Standard Invoice</option>
                <option value="credit_note">Credit Note</option>
                <option value="debit_note">Debit Note</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[#475569]">Invoice Date</label>
              <input
                type="date"
                value={invoiceDate}
                onChange={(e) => setInvoiceDate(e.target.value)}
                disabled={isCompleted || isQuarantined}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#475569]">Due Date</label>
              <input
                type="date"
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
                disabled={isCompleted || isQuarantined}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
              />
            </div>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-[#0F172A]">Editable Line Items</span>
              {!isCompleted && !isQuarantined && (
                <button
                  type="button"
                  onClick={() =>
                    setLines((prev) => [
                      ...prev,
                      {
                        line_ref: String((prev.length + 1) * 10),
                        description: "Additional line",
                        qty: 1,
                        unit_price_paise: 10000,
                        tax_paise: 0,
                      },
                    ])
                  }
                  className="text-xs font-medium text-[#0F766E] hover:underline"
                >
                  + Add line
                </button>
              )}
            </div>
            <table className="w-full border-collapse text-left text-xs">
              <thead className="bg-[#F8FAFC] text-[#64748B]">
                <tr>
                  <th className="px-2 py-1.5">Ref</th>
                  <th className="px-2 py-1.5">Description</th>
                  <th className="px-2 py-1.5">Qty</th>
                  <th className="px-2 py-1.5">Unit (paise)</th>
                  <th className="px-2 py-1.5">Tax (paise)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {lines.map((ln, idx) => (
                  <tr key={idx}>
                    <td className="p-1">
                      <input
                        type="text"
                        value={ln.line_ref}
                        onChange={(e) =>
                          setLines((prev) =>
                            prev.map((r, i) => (i === idx ? { ...r, line_ref: e.target.value } : r))
                          )
                        }
                        className="h-8 w-14 rounded border border-[#E2E8F0] px-1.5"
                      />
                    </td>
                    <td className="p-1">
                      <input
                        type="text"
                        value={ln.description}
                        onChange={(e) =>
                          setLines((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, description: e.target.value } : r
                            )
                          )
                        }
                        className="h-8 w-full rounded border border-[#E2E8F0] px-1.5"
                      />
                    </td>
                    <td className="p-1">
                      <input
                        type="number"
                        min={1}
                        value={ln.qty}
                        onChange={(e) =>
                          setLines((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, qty: Number(e.target.value) || 1 } : r
                            )
                          )
                        }
                        className="h-8 w-16 rounded border border-[#E2E8F0] px-1.5 tabular-nums"
                      />
                    </td>
                    <td className="p-1">
                      <input
                        type="number"
                        min={1}
                        value={ln.unit_price_paise}
                        onChange={(e) =>
                          setLines((prev) =>
                            prev.map((r, i) =>
                              i === idx
                                ? { ...r, unit_price_paise: Number(e.target.value) || 0 }
                                : r
                            )
                          )
                        }
                        className="h-8 w-24 rounded border border-[#E2E8F0] px-1.5 tabular-nums"
                      />
                    </td>
                    <td className="p-1">
                      <input
                        type="number"
                        min={0}
                        value={ln.tax_paise}
                        onChange={(e) =>
                          setLines((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, tax_paise: Number(e.target.value) || 0 } : r
                            )
                          )
                        }
                        className="h-8 w-20 rounded border border-[#E2E8F0] px-1.5 tabular-nums"
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Bottom: Validation findings & human confirmation */}
      <section className="flex shrink-0 flex-wrap items-center justify-between gap-3 rounded-lg border border-[#E2E8F0] bg-white p-3.5 text-xs">
        <div className="space-y-1">
          <div className="font-semibold text-[#0F172A]">Validation Findings</div>
          {findings.length === 0 ? (
            <div className="text-[#166534]">All required fields extracted; ready for confirmation.</div>
          ) : (
            findings.map((f, idx) => (
              <div key={idx} className="text-[#B45309]">
                • [{String(f.field)}] {String(f.message)}
              </div>
            ))
          )}
        </div>
        {!isQuarantined && !isCompleted && (
          <button
            type="button"
            disabled={!invoiceNumber.trim() || verifyMutation.isPending}
            onClick={() => verifyMutation.mutate()}
            className="h-9 rounded-md bg-[#0F766E] px-4 text-[13px] font-medium text-white hover:bg-[#115E59] disabled:opacity-50"
          >
            {verifyMutation.isPending
              ? "Creating invoice & matching..."
              : "Confirm & create invoice"}
          </button>
        )}
      </section>
    </div>
  );
}
