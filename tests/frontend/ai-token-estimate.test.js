import { describe, expect, it, vi } from "vitest";

import { createDom, dispatch, flushAsync, loadScript, stubBootstrapModals } from "./support/dom.js";

function estimateForm() {
    return `<form data-ai-token-estimate-url="/estimate">
        <input name="transaction_ids" value="7">
        <button type="submit" name="action" value="categorize">Categorize</button>
    </form>`;
}

describe("AI usage confirmation", () => {
    it("estimates before submission and forwards the original submitter once after confirmation", async () => {
        const dom = createDom(estimateForm());
        const { document } = dom.window;
        stubBootstrapModals(dom);
        let resolveEstimate;
        dom.window.fetch = vi.fn(
            () =>
                new Promise((resolve) => {
                    resolveEstimate = resolve;
                })
        );
        loadScript(dom, "core.js");
        loadScript(dom, "ai-token-estimate.js");
        const form = document.querySelector("form");
        const submitter = form.querySelector("button");
        const submissions = [];
        form.addEventListener("submit", (event) => {
            event.preventDefault();
            submissions.push(event.submitter);
        });
        form.dispatchEvent(new dom.window.SubmitEvent("submit", { bubbles: true, cancelable: true, submitter }));
        const confirm = document.querySelector("[data-ai-token-estimate-confirm]");
        expect(confirm.disabled).toBe(true);
        expect(submissions).toHaveLength(0);
        const [, request] = dom.window.fetch.mock.calls[0];
        expect(request.headers["X-CSRF-Token"]).toBe("test-csrf");
        expect(request.body.get("transaction_ids")).toBe("7");
        expect(request.body.get("action")).toBe("categorize");
        expect(request.body.has("ai_token_estimate_confirmed")).toBe(false);

        resolveEstimate({
            ok: true,
            headers: { get: () => "application/json" },
            json: async () => ({
                ok: true,
                estimate: { request_count: 1, input_tokens: 120, expected_output_tokens: 80, total_tokens: 200 },
            }),
        });
        await flushAsync();
        expect(confirm.disabled).toBe(false);
        expect(document.querySelector("[data-ai-token-estimate-message]").textContent).toContain("200 tokens");
        confirm.click();
        await flushAsync();

        expect(dom.window.fetch).toHaveBeenCalledOnce();
        expect(submissions).toEqual([submitter]);
        expect(new dom.window.FormData(form).get("ai_token_estimate_confirmed")).toBe("1");
        expect(form.dataset.aiTokenEstimateBypass).toBeUndefined();
        dom.window.close();
    });

    it("keeps failed estimates unconfirmed and cancellation cannot submit the form", async () => {
        const dom = createDom(estimateForm());
        const { document } = dom.window;
        stubBootstrapModals(dom);
        dom.window.fetch = vi.fn(async () => ({
            ok: false,
            headers: { get: () => "application/json" },
            json: async () => ({ ok: false, message: "Estimate unavailable" }),
        }));
        loadScript(dom, "core.js");
        loadScript(dom, "ai-token-estimate.js");
        const form = document.querySelector("form");
        form.requestSubmit = vi.fn();
        dispatch(dom.window, form, "submit");
        await flushAsync();

        expect(document.querySelector("[data-ai-token-estimate-error]").textContent).toBe("Estimate unavailable");
        expect(document.querySelector("[data-ai-token-estimate-confirm]").disabled).toBe(true);
        dispatch(dom.window, document.getElementById("ai-token-estimate-modal"), "hidden.bs.modal");
        document.querySelector("[data-ai-token-estimate-confirm]").disabled = false;
        document.querySelector("[data-ai-token-estimate-confirm]").click();

        expect(form.requestSubmit).not.toHaveBeenCalled();
        expect(new dom.window.FormData(form).has("ai_token_estimate_confirmed")).toBe(false);
        dom.window.close();
    });
});
