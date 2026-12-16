import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";

export function FinancialAssistantPage() {
  const qc = useQueryClient();
  const [question, setQuestion] = useState("");
  const [err, setErr] = useState("");
  const { data } = useQuery({
    queryKey: ["assistant-history"],
    queryFn: ({ signal }) => api.listAssistantHistory(signal),
  });

  const askMut = useMutation({
    mutationFn: () => api.askFinancialAssistant({ question }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["assistant-history"] });
      setQuestion("");
      setErr("");
    },
    onError: (e: Error) => setErr(e.message),
  });

  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
          Financial Intelligence Assistant (Read-Only)
        </h1>
        <p className="mt-0.5 text-[13px] text-[#64748B]">
          Answers are grounded in deterministic reports and tenant Hindsight precedents. Zero SQL or
          payment execution.
        </p>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-3">
        {err && <div className="text-[12px] text-[#B91C1C]">{err}</div>}
        <div className="flex gap-2">
          <input
            placeholder="Ask e.g. Why are supplier invoices flagged or what is our net profit?"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            className="flex-1 rounded border border-[#CBD5E1] px-3 py-2 text-[13px]"
          />
          <button
            onClick={() => askMut.mutate()}
            disabled={!question.trim() || askMut.isPending}
            className="rounded-md bg-[#2563EB] px-4 py-2 text-[13px] font-medium text-white disabled:opacity-50"
          >
            {askMut.isPending ? "Analyzing..." : "Ask"}
          </button>
        </div>
      </div>

      <div className="space-y-3">
        {items.map((q) => (
          <div key={String(q.id)} className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-2">
            <div className="text-[13px] font-semibold text-[#0F172A]">
              {String(q.question)}
            </div>
            <pre className="whitespace-pre-wrap font-sans text-[13px] text-[#334155]">
              {String(q.answer_markdown)}
            </pre>
            <div className="text-[11px] font-mono text-[#64748B]">
              Model: {String(q.model_used)} · Citations:{" "}
              {JSON.stringify(q.citations ?? [])}
            </div>
          </div>
        ))}
      </div>
      </div>
    </div>
  );
}
