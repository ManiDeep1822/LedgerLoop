import { useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { formatLabel } from "@/lib/format";

const ACTIONS = [
  "recommend_approve",
  "hold",
  "request_information",
  "reject_duplicate",
  "prioritise_payment_review",
  "escalate",
];

interface CorrectionDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  defaultAction: string;
  isSubmitting: boolean;
  errorMessage: string | null;
  onSubmit: (action: string, reason: string) => void;
}

export function CorrectionDialog({
  open,
  onOpenChange,
  defaultAction,
  isSubmitting,
  errorMessage,
  onSubmit,
}: CorrectionDialogProps) {
  const [action, setAction] = useState(defaultAction);
  const [reason, setReason] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (reason.trim().length < 5) {
      setLocalError("Please provide a clear explanation (at least 5 characters).");
      return;
    }
    setLocalError(null);
    onSubmit(action, reason.trim());
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-[#0F172A]/40" />
        <Dialog.Content className="fixed top-1/2 left-1/2 z-50 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-lg">
          <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
            <Dialog.Title className="text-base font-semibold text-[#0F172A]">
              Correct recommendation
            </Dialog.Title>
            <Dialog.Close asChild>
              <button
                type="button"
                className="rounded p-1 text-[#64748B] hover:bg-[#F1F5F9]"
                aria-label="Close dialog"
              >
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>

          <form onSubmit={handleSubmit} className="mt-4 space-y-3.5 text-[13px]">
            <div>
              <label htmlFor="correction-action" className="block font-medium text-[#475569]">
                Verified action
              </label>
              <select
                id="correction-action"
                value={action}
                onChange={(e) => setAction(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5 text-[#0F172A]"
              >
                {ACTIONS.map((a) => (
                  <option key={a} value={a}>
                    {formatLabel(a)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="correction-reason" className="block font-medium text-[#475569]">
                Reason for correction (retained in Hindsight)
              </label>
              <textarea
                id="correction-reason"
                rows={3}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Explain the vendor practice, policy rule, or verified document fact..."
                className="mt-1 w-full rounded-md border border-[#E2E8F0] p-2.5 text-[#0F172A] placeholder:text-[#64748B] focus:border-[#0F766E] focus:outline-none"
              />
            </div>

            {(localError || errorMessage) && (
              <div className="rounded border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs text-[#B91C1C]">
                {localError || errorMessage}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-1">
              <Dialog.Close asChild>
                <button
                  type="button"
                  className="h-9 rounded-md border border-[#E2E8F0] bg-white px-3 font-medium text-[#475569] hover:bg-[#F8FAFC]"
                >
                  Cancel
                </button>
              </Dialog.Close>
              <button
                type="submit"
                disabled={isSubmitting}
                className="h-9 rounded-md bg-[#0F766E] px-4 font-medium text-white hover:bg-[#115E59] disabled:opacity-50"
              >
                {isSubmitting ? "Saving..." : "Save & retain"}
              </button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
