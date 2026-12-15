import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/services/api";

interface NewCaseDialogProps {
  vendors: Array<{ id: string; name: string }>;
  onCreated: (caseId: string) => void;
}

export function NewCaseDialog({ vendors, onCreated }: NewCaseDialogProps) {
  const [open, setOpen] = useState(false);
  const [vendorId, setVendorId] = useState(vendors[0]?.id ?? "VND-001");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [poId, setPoId] = useState("");
  const [qty, setQty] = useState("100");
  const [unitPriceInr, setUnitPriceInr] = useState("1842");
  const [extraChargeInr, setExtraChargeInr] = useState("0");
  const [taxInr, setTaxInr] = useState("33156");
  const [dueInDays, setDueInDays] = useState("15");
  const [formError, setFormError] = useState<string | null>(null);

  const queryClient = useQueryClient();

  const mutation = useMutation({
    mutationFn: api.createException,
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["exceptions"] });
      toast.success(`Created synthetic case ${res.id}`);
      setOpen(false);
      setInvoiceNumber("");
      onCreated(res.id);
    },
    onError: (err: Error) => {
      setFormError(err.message);
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!invoiceNumber.trim()) {
      setFormError("Invoice number is required.");
      return;
    }
    const parsedQty = Number.parseInt(qty, 10);
    const parsedPrice = Math.round(Number.parseFloat(unitPriceInr) * 100);
    const parsedExtra = Math.round(Number.parseFloat(extraChargeInr || "0") * 100);
    const parsedTax = Math.round(Number.parseFloat(taxInr || "0") * 100);
    const parsedDue = Number.parseInt(dueInDays, 10);

    if (
      Number.isNaN(parsedQty) ||
      parsedQty <= 0 ||
      Number.isNaN(parsedPrice) ||
      parsedPrice <= 0
    ) {
      setFormError("Quantity and unit price must be positive numbers.");
      return;
    }

    mutation.mutate({
      vendor_id: vendorId || vendors[0]?.id || "VND-001",
      invoice_number: invoiceNumber.trim(),
      po_id: poId.trim() || null,
      qty: parsedQty,
      unit_price_paise: parsedPrice,
      extra_charge_paise: parsedExtra,
      tax_paise: parsedTax,
      due_in_days: Number.isNaN(parsedDue) ? 15 : parsedDue,
    });
  };

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <button
          type="button"
          className="h-9 rounded-md bg-[#0F766E] px-3.5 text-[13px] font-medium text-white hover:bg-[#115E59] focus:outline-none focus:ring-2 focus:ring-[#0F766E] focus:ring-offset-2"
        >
          New case
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-[#0F172A]/40" />
        <Dialog.Content className="fixed top-1/2 left-1/2 z-50 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-lg">
          <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
            <Dialog.Title className="text-base font-semibold text-[#0F172A]">
              Create synthetic exception case
            </Dialog.Title>
            <Dialog.Close asChild>
              <button
                type="button"
                className="rounded p-1 text-[#64748B] hover:bg-[#F1F5F9]"
                aria-label="Close"
              >
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>

          <form onSubmit={handleSubmit} className="mt-4 space-y-3 text-[13px]">
            <div>
              <label className="block font-medium text-[#475569]">Vendor</label>
              <select
                value={vendorId}
                onChange={(e) => setVendorId(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5 text-[#0F172A]"
              >
                {vendors.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name} ({v.id})
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block font-medium text-[#475569]">Invoice number</label>
                <input
                  type="text"
                  value={invoiceNumber}
                  onChange={(e) => setInvoiceNumber(e.target.value)}
                  placeholder="SST-2299"
                  className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
                />
              </div>
              <div>
                <label className="block font-medium text-[#475569]">PO ID (optional)</label>
                <input
                  type="text"
                  value={poId}
                  onChange={(e) => setPoId(e.target.value)}
                  placeholder="PO-4500025"
                  className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block font-medium text-[#475569]">Quantity</label>
                <input
                  type="number"
                  value={qty}
                  onChange={(e) => setQty(e.target.value)}
                  className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5 tabular-nums"
                />
              </div>
              <div>
                <label className="block font-medium text-[#475569]">Unit price (INR)</label>
                <input
                  type="number"
                  step="0.01"
                  value={unitPriceInr}
                  onChange={(e) => setUnitPriceInr(e.target.value)}
                  className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5 tabular-nums"
                />
              </div>
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block font-medium text-[#475569]">Extra (INR)</label>
                <input
                  type="number"
                  step="0.01"
                  value={extraChargeInr}
                  onChange={(e) => setExtraChargeInr(e.target.value)}
                  className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5 tabular-nums"
                />
              </div>
              <div>
                <label className="block font-medium text-[#475569]">Tax (INR)</label>
                <input
                  type="number"
                  step="0.01"
                  value={taxInr}
                  onChange={(e) => setTaxInr(e.target.value)}
                  className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5 tabular-nums"
                />
              </div>
              <div>
                <label className="block font-medium text-[#475569]">Due (days)</label>
                <input
                  type="number"
                  value={dueInDays}
                  onChange={(e) => setDueInDays(e.target.value)}
                  className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5 tabular-nums"
                />
              </div>
            </div>

            {formError && (
              <div className="rounded border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs text-[#B91C1C]">
                {formError}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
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
                disabled={mutation.isPending}
                className="h-9 rounded-md bg-[#0F766E] px-4 font-medium text-white hover:bg-[#115E59] disabled:opacity-50"
              >
                {mutation.isPending ? "Creating..." : "Create case"}
              </button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
