import { readFileSync } from "node:fs";

import { expect, it, vi } from "vitest";

import { createDom, loadBootstrap, loadScript } from "./support/dom.js";

it("opens the transaction template action dropdown without competing Bootstrap instances", () => {
    const template = readFileSync(
        new URL("../../src/finance_app/templates/transactions.html", import.meta.url),
        "utf8"
    );
    const templateDom = createDom(template);
    const menuMarkup = templateDom.window.document.querySelector(".transaction-action-menu").outerHTML;
    templateDom.window.close();
    const dom = createDom(`${menuMarkup}<button data-bs-tooltip title="Ordinary help">Help</button>`);
    const { document } = dom.window;
    const errors = vi.spyOn(dom.window.console, "error");
    loadBootstrap(dom);
    loadScript(dom, "core.js");
    dom.window.financeApp.runInitializers(document);
    const trigger = document.querySelector('[data-bs-toggle="dropdown"]');
    const menu = document.querySelector(".dropdown-menu");
    trigger.click();
    expect(menu.classList.contains("show")).toBe(true);
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    expect(dom.window.bootstrap.Dropdown.getInstance(trigger)).not.toBeNull();
    expect(dom.window.bootstrap.Tooltip.getInstance(trigger)).toBeNull();
    expect(dom.window.bootstrap.Tooltip.getInstance(document.querySelector("[data-bs-tooltip]"))).not.toBeNull();
    dom.window.financeApp.runInitializers(document);
    trigger.click();
    expect(menu.classList.contains("show")).toBe(false);
    expect(errors).not.toHaveBeenCalled();
    errors.mockRestore();
    dom.window.close();
});
