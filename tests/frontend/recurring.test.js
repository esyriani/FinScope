import { describe, expect, it, vi } from "vitest";

import { createDom, flushAsync, loadScript, stubBootstrapModals } from "./support/dom.js";

function recurringDom() {
    const item = {
        id: "pattern-7",
        patternKey: "merchant-7-spending",
        merchantId: 7,
        matchType: "merchant",
        merchant: "<img src=x onerror=alert(1)>",
        type: "spending",
        status: "expected",
        userStatus: "detected",
        active: 1,
        frequency: "Monthly",
        amount: 12.34,
        date: "2026-12-15",
        lastSeen: "2026-11-15",
        observedMonths: 3,
        confidence: "High",
        occurrences: [],
        matchDetails: { date_tolerance_days: 5, amount_tolerance: 1 },
    };
    const details = [
        "subtitle",
        "user-status",
        "type",
        "frequency",
        "amount",
        "date",
        "last-seen",
        "observed",
        "confidence",
        "explanation",
        "match",
    ]
        .map((name) => `<span data-recurring-detail-${name}></span>`)
        .join("");
    const dom = createDom(`
        <section data-recurring-dynamic data-recurring-confirm-url="/recurring/confirm"
            data-recurring-ignore-url="/recurring/ignore" data-recurring-edit-url="/recurring/edit">
            <div data-recurring-id="pattern-7">
                <button data-recurring-detail-trigger>Details</button>
                <span data-recurring-row-state></span><button data-recurring-row-confirm>Confirm</button>
            </div>
        </section>
        <script id="recurring-activity-data" type="application/json">${JSON.stringify({ "pattern-7": item })}</script>
        <div id="recurring-activity-modal" class="modal">
            <h2 id="recurring-activity-modal-title"></h2>${details}
            <table><tbody data-recurring-detail-occurrences></tbody></table>
            <p class="alert d-none" data-recurring-detail-action-status></p>
            <button data-recurring-confirm-action>Confirm</button>
            <button data-recurring-ignore-action>Remove</button>
            <button data-recurring-edit-action>Edit</button>
            <div class="d-none" data-recurring-edit-panel>
                <input data-recurring-edit-frequency><input data-recurring-edit-date>
                <input data-recurring-edit-amount><input data-recurring-edit-date-tolerance>
                <input data-recurring-edit-amount-tolerance><input data-recurring-edit-active>
                <button data-recurring-save-edit-action>Save</button>
            </div>
        </div>
    `);
    stubBootstrapModals(dom);
    loadScript(dom, "core.js");
    loadScript(dom, "recurring.js");
    dom.window.financeApp.runInitializers(dom.window.document);
    return dom;
}

describe("recurring detail decisions", () => {
    it("confirms, edits and removes a pattern while keeping the row and modal in sync", async () => {
        const dom = recurringDom();
        const { document } = dom.window;
        dom.window.fetch = vi
            .fn()
            .mockResolvedValueOnce({ ok: true, json: async () => ({ ok: true, userStatus: "confirmed", active: 1 }) })
            .mockResolvedValueOnce({ ok: true, json: async () => ({ ok: true, active: 1 }) })
            .mockResolvedValueOnce({ ok: true, json: async () => ({ ok: true, userStatus: "ignored", active: 0 }) });
        const row = document.querySelector("[data-recurring-id]");
        const modal = document.querySelector(".modal");
        document.querySelector("[data-recurring-detail-trigger]").click();
        expect(document.querySelector("h2").textContent).toBe("<img src=x onerror=alert(1)>");
        expect(modal.querySelector("img")).toBeNull();

        document.querySelector("[data-recurring-confirm-action]").click();
        await flushAsync();
        expect(row.dataset.recurringUserStatus).toBe("confirmed");
        expect(document.querySelector("[data-recurring-confirm-action]").disabled).toBe(true);
        expect(row.querySelector("[data-recurring-row-confirm]").getAttribute("aria-disabled")).toBe("true");
        const [url, request] = dom.window.fetch.mock.calls[0];
        expect(url).toBe("/recurring/confirm");
        expect(request.headers["X-CSRF-Token"]).toBe("test-csrf");
        expect(JSON.parse(request.body)).toMatchObject({ patternKey: "merchant-7-spending", merchantId: 7 });

        document.querySelector("[data-recurring-edit-action]").click();
        document.querySelector("[data-recurring-edit-amount]").value = "15.50";
        document.querySelector("[data-recurring-save-edit-action]").click();
        await flushAsync();
        expect(JSON.parse(dom.window.fetch.mock.calls[1][1].body)).toMatchObject({
            typicalAmount: "15.50",
            active: "active",
        });
        expect(row.dataset.recurringUserStatus).toBe("edited");
        expect(document.querySelector("[data-recurring-detail-amount]").textContent).toBe("15.50");
        expect(document.querySelector("[data-recurring-edit-panel]").classList.contains("d-none")).toBe(true);

        document.querySelector("[data-recurring-ignore-action]").click();
        await flushAsync();
        expect(dom.window.fetch.mock.calls[2][0]).toBe("/recurring/ignore");
        expect(row.hidden).toBe(true);
        expect(modal.classList.contains("show")).toBe(false);
        dom.window.close();
    });

    it("keeps the previous amount and editable input after the server rejects an edit", async () => {
        const dom = recurringDom();
        const { document } = dom.window;
        dom.window.fetch = vi.fn(async () => ({
            ok: false,
            json: async () => ({ ok: false, message: "Invalid amount." }),
        }));
        document.querySelector("[data-recurring-detail-trigger]").click();
        document.querySelector("[data-recurring-edit-action]").click();
        document.querySelector("[data-recurring-edit-amount]").value = "invalid";
        document.querySelector("[data-recurring-save-edit-action]").click();
        await flushAsync();
        expect(document.querySelector("[data-recurring-detail-amount]").textContent).toBe("12.34");
        expect(document.querySelector("[data-recurring-edit-panel]").classList.contains("d-none")).toBe(false);
        expect(document.querySelector("[data-recurring-edit-amount]").value).toBe("invalid");
        expect(document.querySelector("[data-recurring-detail-action-status]").textContent).toBe("Invalid amount.");
        expect(document.querySelector("[data-recurring-detail-action-status]").classList.contains("alert-danger")).toBe(
            true
        );
        expect(document.querySelector("[data-recurring-id]").dataset.recurringUserStatus).toBe("detected");
        dom.window.close();
    });
});
