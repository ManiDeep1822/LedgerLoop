import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { App } from "../src/App";

function mockFetch() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/auth/me")) {
        return {
          ok: true,
          json: async () => ({
            user: {
              id: "USR-DEMO-PN",
              email: "priya.nair@acmedist.local",
              full_name: "Priya Nair",
              mfa_enabled: false,
              mfa_verified: true,
            },
            active_organization: {
              id: "org-demo-acme",
              name: "Acme Distribution (Demo)",
              role: "AP_LEAD",
              approval_limit_paise: 25000000,
            },
            memberships: [
              {
                org_id: "org-demo-acme",
                org_name: "Acme Distribution (Demo)",
                role: "AP_LEAD",
              },
            ],
          }),
        };
      }
      if (url.includes("/system/status")) {
        return {
          ok: true,
          json: async () => ({
            environment: "development",
            timestamp: "2026-12-15T10:00:00Z",
            database: { status: "online", detail: "SQLite connected" },
            memory: { status: "unconfigured", detail: "Not configured" },
            model: { status: "unconfigured", detail: "Not configured" },
          }),
        };
      }
      if (url.includes("/evaluation/runs")) {
        return { ok: true, json: async () => ({ items: [] }) };
      }
      if (url.includes("/exceptions/EXC-201/history")) {
        return { ok: true, json: async () => ({ items: [] }) };
      }
      if (url.includes("/exceptions/EXC-201")) {
        return {
          ok: true,
          json: async () => ({
            case: {
              id: "EXC-201",
              primary_type: "rate_variance",
              severity: "medium",
              status: "open",
              version: 1,
              findings: [],
              created_at: "2026-12-15T10:00:00Z",
              updated_at: "2026-12-15T10:00:00Z",
            },
            vendor: {
              id: "VND-001",
              name: "Sri Sai Traders",
              registration_status: "registered",
              written_terms: "Net 30",
              active: true,
            },
            invoice: {
              id: "INV-201",
              invoice_number: "SST-2287",
              invoice_date: "2026-12-15T10:00:00Z",
              due_date: "2026-12-30T10:00:00Z",
              subtotal_paise: 18420000,
              tax_paise: 3315600,
              total_paise: 21735600,
              items: [],
            },
            po: null,
            grn: { count: 0, items: [] },
            policy: null,
            latest_proposal: null,
            decisions: [],
            latest_memory_operation: null,
          }),
        };
      }
      if (url.includes("/exceptions")) {
        return {
          ok: true,
          json: async () => ({
            items: [
              {
                id: "EXC-201",
                vendor_id: "VND-001",
                vendor_name: "Sri Sai Traders",
                invoice_id: "INV-201",
                invoice_number: "SST-2287",
                po_id: "PO-4500025",
                primary_type: "rate_variance",
                severity: "medium",
                status: "open",
                total_paise: 21735600,
                variance_display: "+1.80%",
                due_date: "2026-12-30T10:00:00Z",
                updated_at: "2026-12-15T10:00:00Z",
                version: 1,
                finding_count: 1,
              },
            ],
            total: 1,
            page: 1,
            page_size: 15,
            vendors: [{ id: "VND-001", name: "Sri Sai Traders" }],
          }),
        };
      }
      return { ok: true, json: async () => ({ items: [] }) };
    })
  );
}

describe("LedgerLoop SaaS workspace", () => {
  it("renders sidebar, exception queue, and INR table row", async () => {
    mockFetch();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/exceptions"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getAllByText("LedgerLoop").length).toBeGreaterThan(0);
      expect(screen.getByText("EXC-201")).toBeInTheDocument();
      expect(screen.getAllByText("Sri Sai Traders").length).toBeGreaterThan(0);
    });
  });

  it("validates Correction dialog reason length on Case Review", async () => {
    mockFetch();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/exceptions/EXC-201"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Three-way invoice comparison")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Correct" }));
    fireEvent.click(screen.getByRole("button", { name: "Save & retain" }));
    expect(
      screen.getByText("Please provide a clear explanation (at least 5 characters).")
    ).toBeInTheDocument();
  });

  it("renders Learning Lab empty state when no runs exist", async () => {
    mockFetch();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/learning-lab"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("No evaluation runs recorded yet")).toBeInTheDocument();
    });
  });
});
