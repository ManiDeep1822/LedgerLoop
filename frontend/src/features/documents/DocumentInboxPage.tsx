import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/services/api";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function DocumentInboxPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["documents", statusFilter],
    queryFn: ({ signal }) => api.listDocuments({ pipeline_status: statusFilter }, signal),
  });

  const uploadMutation = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("entity_type", "inbox");
      fd.append("process_now", "true");
      return api.uploadDocument(fd);
    },
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["documents"] });
      setSelectedFile(null);
      if (res.duplicate_of) {
        toast.warning(`Duplicate SHA-256 detected (matches ${res.duplicate_of})`);
      }
      if (res.document.pipeline_status === "quarantined") {
        toast.error("Document quarantined by malware scanner");
      } else {
        toast.success("Document uploaded & processed");
        navigate(`/inbox/documents/${res.document.id}`);
      }
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-4 lg:h-full lg:min-h-0">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">Document Inbox</h1>
          <p className="text-sm text-[#475569]">
            S3/MinIO-backed ingestion pipeline: quarantine scan, pdfplumber/Tesseract OCR, and human verification
          </p>
        </div>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (selectedFile) uploadMutation.mutate(selectedFile);
        }}
        className="flex shrink-0 flex-wrap items-center justify-between gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px]"
      >
        <div className="flex flex-wrap items-center gap-3">
          <input
            type="file"
            aria-label="Upload financial document"
            accept=".pdf,.png,.jpg,.jpeg,.csv"
            onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
            className="text-xs text-[#475569]"
          />
          <span className="text-xs text-[#64748B]">
            Accepted: Text PDF, Scanned PDF, PNG, JPEG, CSV (max 15 MB)
          </span>
        </div>
        <button
          type="submit"
          disabled={!selectedFile || uploadMutation.isPending}
          className="h-9 rounded-md bg-[#0F766E] px-4 font-medium text-white hover:bg-[#115E59] disabled:opacity-50"
        >
          {uploadMutation.isPending ? "Scanning & extracting..." : "Upload & ingest"}
        </button>
      </form>

      <div className="flex shrink-0 items-center gap-2">
        <select
          aria-label="Filter pipeline status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="h-9 rounded-md border border-[#E2E8F0] bg-white px-2.5 text-[13px]"
        >
          <option value="">All pipeline statuses</option>
          <option value="pending">Pending</option>
          <option value="processing">Processing</option>
          <option value="awaiting_verification">Awaiting verification</option>
          <option value="completed">Completed</option>
          <option value="quarantined">Quarantined</option>
          <option value="failed">Failed</option>
        </select>
      </div>

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        {isLoading ? (
          <div className="h-40 animate-pulse bg-[#F1F5F9]" />
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-sm text-[#64748B]">
            No documents uploaded yet. Upload a PDF, scanned image, or CSV invoice above.
          </div>
        ) : (
          <div className="min-h-0 flex-1 overflow-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead className="sticky top-0 z-10 bg-[#F8FAFC] shadow-[inset_0_-1px_0_#E2E8F0]">
                <tr className="text-xs font-medium text-[#64748B]">
                  <th className="px-4 py-2.5">Document</th>
                  <th className="px-4 py-2.5">Type</th>
                  <th className="px-4 py-2.5">Scan</th>
                  <th className="px-4 py-2.5">Pipeline</th>
                  <th className="px-4 py-2.5">Extractor</th>
                  <th className="px-4 py-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {items.map((d) => (
                  <tr key={String(d.id)} className="h-12 hover:bg-[#F8FAFC]">
                    <td className="px-4 py-2">
                      <Link
                        to={`/inbox/documents/${d.id}`}
                        className="font-medium text-[#0F766E] hover:underline"
                      >
                        {String(d.filename)}
                      </Link>
                      <div className="font-mono text-[11px] text-[#64748B]">{String(d.id)}</div>
                    </td>
                    <td className="px-4 py-2 text-xs text-[#475569]">{String(d.content_type)}</td>
                    <td className="px-4 py-2">
                      <StatusBadge
                        value={d.scan_status === "clean" ? "resolved" : "escalated"}
                        label={String(d.scan_status)}
                      />
                    </td>
                    <td className="px-4 py-2">
                      <StatusBadge
                        value={
                          d.pipeline_status === "completed"
                            ? "resolved"
                            : d.pipeline_status === "quarantined" || d.pipeline_status === "failed"
                              ? "escalated"
                              : "awaiting_information"
                        }
                        label={String(d.pipeline_status)}
                      />
                    </td>
                    <td className="px-4 py-2 text-xs text-[#64748B]">
                      {String(d.extraction_method)}
                      {d.extraction_confidence != null
                        ? ` (${Math.round(Number(d.extraction_confidence) * 100)}%)`
                        : ""}
                    </td>
                    <td className="px-4 py-2 text-right">
                      <Link
                        to={`/inbox/documents/${d.id}`}
                        className="text-xs font-medium text-[#0F766E] hover:underline"
                      >
                        Review →
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
