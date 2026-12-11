"use strict";

const API_BASE = "/api";
const CONVERSATION_STORAGE_KEY = "supportsphere.conversation_id";
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const TICKET_STATUSES = new Set(["open", "in_progress", "resolved", "closed", "escalated"]);
const TICKET_PRIORITIES = new Set(["low", "medium", "normal", "high", "urgent"]);
const PAGE_SIZE = 50;

async function apiRequest(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: options.method || "GET",
      headers: options.body ? { "Content-Type": "application/json" } : undefined,
      body: options.body ? JSON.stringify(options.body) : undefined,
    });
  } catch {
    throw new Error("Could not reach SupportSphere. Check your connection and try again.");
  }

  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error("SupportSphere returned an unreadable response. Please try again.");
  }

  if (!response.ok) {
    const detail = data && data.detail;
    if (typeof detail === "string" && detail.trim()) throw new Error(detail);
    if (Array.isArray(detail)) {
      const messages = detail.map((item) => {
        if (!item || typeof item.msg !== "string") return "";
        const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : "";
        return field ? `${field}: ${item.msg}` : item.msg;
      }).filter(Boolean);
      if (messages.length) throw new Error(messages.join(" "));
    }
    throw new Error(`The request could not be completed (HTTP ${response.status}).`);
  }
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    throw new Error("SupportSphere returned an unexpected response. Please try again.");
  }
  return data;
}

function setFeedback(element, message, kind = "error") {
  if (!element) return;
  element.textContent = message;
  element.classList.toggle("feedback-error", kind === "error" && Boolean(message));
  element.classList.toggle("feedback-success", kind === "success" && Boolean(message));
}

function appendMessage(history, role, text) {
  const article = document.createElement("article");
  article.className = `message message-${role}`;
  if (role === "assistant") {
    const avatar = document.createElement("span");
    avatar.className = "message-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = "S";
    article.append(avatar);
  }
  const content = document.createElement("div");
  content.className = "message-content";
  const paragraph = document.createElement("p");
  paragraph.textContent = text;
  const label = document.createElement("time");
  label.textContent = role === "user" ? "You" : "SupportSphere";
  content.append(paragraph, label);
  article.append(content);
  history.append(article);
  history.scrollTop = history.scrollHeight;
  return article;
}

function initializeChat() {
  const chatForm = document.querySelector("#chat-form");
  const ticketForm = document.querySelector("#create-ticket-form");
  if (!chatForm || !ticketForm) return;

  const history = document.querySelector("#message-history");
  const chatFeedback = document.querySelector("#chat-feedback");
  const sendButton = document.querySelector("#send-message");
  const messageInput = document.querySelector("#chat-message");
  const ticketPanel = document.querySelector("#ticket-form");
  const toggleTicketForm = document.querySelector("#toggle-ticket-form");
  const ticketFeedback = document.querySelector("#ticket-feedback");
  const createTicketButton = document.querySelector("#create-ticket-button");
  let conversationId = null;
  try {
    const savedId = sessionStorage.getItem(CONVERSATION_STORAGE_KEY);
    if (savedId && UUID_PATTERN.test(savedId)) conversationId = savedId;
    else if (savedId) sessionStorage.removeItem(CONVERSATION_STORAGE_KEY);
  } catch {
    setFeedback(chatFeedback, "Conversation continuity is unavailable in this browser session.");
  }

  const showTicketForm = (show) => {
    ticketPanel.hidden = !show;
    toggleTicketForm.setAttribute("aria-expanded", String(show));
    if (show) document.querySelector("#ticket-subject").focus();
  };
  toggleTicketForm.addEventListener("click", () => showTicketForm(ticketPanel.hidden));
  if (window.location.hash === "#ticket-form") showTicketForm(true);

  chatForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = messageInput.value.trim();
    const customerName = document.querySelector("#customer-name").value.trim();
    if (!message) {
      messageInput.focus();
      return;
    }
    setFeedback(chatFeedback, "");
    appendMessage(history, "user", message);
    const pending = appendMessage(history, "assistant", "Thinking...");
    pending.classList.add("message-pending");
    sendButton.disabled = true;
    sendButton.textContent = "Sending...";
    chatForm.setAttribute("aria-busy", "true");

    const payload = { message };
    if (customerName) payload.customer_name = customerName;
    if (conversationId) payload.conversation_id = conversationId;
    try {
      const result = await apiRequest("/chat", { method: "POST", body: payload });
      if (typeof result.reply !== "string" || !result.reply.trim() ||
          typeof result.conversation_id !== "string" || !UUID_PATTERN.test(result.conversation_id)) {
        throw new Error("SupportSphere returned an incomplete chat response. Please try again.");
      }
      pending.remove();
      appendMessage(history, "assistant", result.reply);
      conversationId = result.conversation_id;
      let persistenceWarning = "";
      try {
        sessionStorage.setItem(CONVERSATION_STORAGE_KEY, conversationId);
      } catch {
        persistenceWarning = "Your reply arrived, but this browser could not save the conversation for later messages.";
      }
      messageInput.value = "";
      setFeedback(chatFeedback, persistenceWarning);
    } catch (error) {
      pending.remove();
      setFeedback(chatFeedback, error instanceof Error
        ? error.message
        : "The message could not be sent. Please try again.");
    } finally {
      sendButton.disabled = false;
      sendButton.textContent = "Send message ↑";
      chatForm.removeAttribute("aria-busy");
      messageInput.focus();
    }
  });

  ticketForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const formData = new FormData(ticketForm);
    const payload = {
      subject: String(formData.get("subject") || "").trim(),
      message: String(formData.get("message") || "").trim(),
      customer_email: String(formData.get("customer_email") || "").trim(),
      priority: String(formData.get("priority") || "normal"),
    };
    const customerName = String(formData.get("customer_name") || "").trim();
    if (customerName) payload.customer_name = customerName;
    setFeedback(ticketFeedback, "");
    createTicketButton.disabled = true;
    createTicketButton.textContent = "Submitting...";
    ticketForm.setAttribute("aria-busy", "true");
    try {
      const result = await apiRequest("/tickets", { method: "POST", body: payload });
      if (typeof result.id !== "string" || typeof result.status !== "string" ||
          typeof result.subject !== "string") {
        throw new Error("SupportSphere returned an incomplete ticket response. Please try again.");
      }
      ticketForm.reset();
      setFeedback(ticketFeedback, `Ticket created: ${result.id}. You can review it in the ticket dashboard.`, "success");
      const dashboardLink = document.createElement("a");
      dashboardLink.href = "/dashboard";
      dashboardLink.textContent = " Open ticket dashboard";
      ticketFeedback.append(dashboardLink);
    } catch (error) {
      setFeedback(ticketFeedback, error instanceof Error
        ? error.message
        : "The ticket could not be created. Please try again.");
    } finally {
      createTicketButton.disabled = false;
      createTicketButton.textContent = "Submit ticket";
      ticketForm.removeAttribute("aria-busy");
    }
  });
}

function createBadge(value, values, category) {
  const badge = document.createElement("span");
  const normalized = typeof value === "string" ? value : "";
  const safeValue = values.has(normalized) ? normalized : "unknown";
  badge.className = `badge badge-${category}-${safeValue}`;
  badge.textContent = normalized.replaceAll("_", " ") || "Unknown";
  return badge;
}

function formatDate(value) {
  if (typeof value !== "string") return "Not available";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function addDefinition(container, label, value) {
  const wrapper = document.createElement("div");
  wrapper.className = "detail-field";
  const term = document.createElement("dt");
  term.textContent = label;
  const description = document.createElement("dd");
  description.textContent = value === null || value === undefined || value === ""
    ? "Not provided"
    : String(value);
  wrapper.append(term, description);
  container.append(wrapper);
}

function initializeDashboard() {
  const ticketList = document.querySelector("#ticket-list");
  if (!ticketList) return;
  const statusFilter = document.querySelector("#status-filter");
  const refreshButton = document.querySelector("#refresh-tickets");
  const count = document.querySelector("#ticket-count");
  const feedback = document.querySelector("#dashboard-feedback");
  const detailPanel = document.querySelector("#ticket-detail");
  const detailContent = document.querySelector("#ticket-detail-content");
  const closeDetailButton = document.querySelector("#close-ticket-detail");
  let loadedTickets = 0;
  let totalTickets = 0;
  let requestInProgress = false;

  const showState = (message, loading = false) => {
    const state = document.createElement("div");
    state.className = `state-card${loading ? " state-loading" : ""}`;
    if (loading) {
      const spinner = document.createElement("span");
      spinner.className = "state-spinner";
      spinner.setAttribute("aria-hidden", "true");
      state.append(spinner);
    }
    const text = document.createElement("p");
    text.textContent = message;
    state.append(text);
    ticketList.replaceChildren(state);
  };

  const appendTicket = (ticket) => {
    const card = document.createElement("article");
    card.className = "ticket-card";
    const main = document.createElement("div");
    main.className = "ticket-card-main";
    const topLine = document.createElement("div");
    topLine.className = "ticket-card-topline";
    const subject = document.createElement("h3");
    subject.textContent = typeof ticket.subject === "string" ? ticket.subject : "Untitled ticket";
    topLine.append(subject, createBadge(ticket.status, TICKET_STATUSES, "status"));
    main.append(topLine);

    const meta = document.createElement("div");
    meta.className = "ticket-card-meta";
    const id = document.createElement("span");
    id.className = "ticket-id";
    id.textContent = `#${ticket.id}`;
    const created = document.createElement("span");
    created.textContent = `Created ${formatDate(ticket.created_at)}`;
    meta.append(id, createBadge(ticket.priority, TICKET_PRIORITIES, "priority"), created);
    main.append(meta);

    const customer = document.createElement("p");
    customer.className = "ticket-customer";
    customer.textContent = [ticket.customer_name, ticket.customer_email].filter(Boolean).join(" · ") || "Customer details unavailable";
    main.append(customer);

    const actions = document.createElement("div");
    actions.className = "ticket-card-actions";
    const viewButton = document.createElement("button");
    viewButton.className = "button button-secondary button-small";
    viewButton.type = "button";
    viewButton.textContent = "View details";
    viewButton.addEventListener("click", () => loadTicketDetail(ticket.id));
    actions.append(viewButton);
    card.append(main, actions);
    ticketList.append(card);
  };

  const updateCount = () => {
    const noun = loadedTickets === 1 ? "ticket" : "tickets";
    count.textContent = totalTickets > loadedTickets
      ? `Showing ${loadedTickets} of ${totalTickets} ${noun}`
      : `${totalTickets} ${noun}`;
  };

  const fetchTickets = async (reset = true) => {
    if (requestInProgress) return;
    requestInProgress = true;
    refreshButton.disabled = true;
    statusFilter.disabled = true;
    setFeedback(feedback, "");
    if (reset) {
      loadedTickets = 0;
      totalTickets = 0;
      count.textContent = "Loading tickets...";
      showState("Loading your tickets...", true);
    } else {
      const loadMore = document.querySelector("#load-more-tickets");
      if (loadMore) {
        loadMore.disabled = true;
        loadMore.textContent = "Loading...";
      }
    }

    try {
      const offset = reset ? 0 : loadedTickets;
      const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
      if (statusFilter.value) params.set("status", statusFilter.value);
      const result = await apiRequest(`/tickets?${params.toString()}`);
      if (!Array.isArray(result.items) || !Number.isInteger(result.total) || result.total < 0) {
        throw new Error("SupportSphere returned an invalid ticket list. Please refresh and try again.");
      }
      if (reset) ticketList.replaceChildren();
      if (result.items.some((ticket) => (
        !ticket || typeof ticket !== "object" || typeof ticket.id !== "string"
      ))) {
        throw new Error("SupportSphere returned an invalid ticket entry. Please refresh and try again.");
      }
      result.items.forEach(appendTicket);
      loadedTickets += result.items.length;
      totalTickets = result.total;
      updateCount();
      if (loadedTickets === 0) {
        showState(statusFilter.value
          ? "No tickets match this status."
          : "No support tickets yet. Start a conversation or create a ticket when you need help.");
      } else {
        const oldButton = document.querySelector("#load-more-tickets");
        if (oldButton) oldButton.remove();
        if (loadedTickets < totalTickets) {
          const loadMore = document.createElement("button");
          loadMore.id = "load-more-tickets";
          loadMore.className = "button button-secondary load-more-button";
          loadMore.type = "button";
          loadMore.textContent = "Load more tickets";
          loadMore.addEventListener("click", () => fetchTickets(false));
          ticketList.append(loadMore);
        }
      }
    } catch (error) {
      setFeedback(feedback, error instanceof Error
        ? error.message
        : "Tickets could not be loaded. Please try again.");
      if (reset) {
        count.textContent = "Tickets could not be loaded";
        showState("There was a problem loading tickets.");
      }
    } finally {
      requestInProgress = false;
      refreshButton.disabled = false;
      statusFilter.disabled = false;
      const loadMore = document.querySelector("#load-more-tickets");
      if (loadMore && loadedTickets >= totalTickets) loadMore.remove();
      else if (loadMore) {
        loadMore.disabled = false;
        loadMore.textContent = "Load more tickets";
      }
    }
  };

  async function loadTicketDetail(ticketId) {
    detailPanel.hidden = false;
    detailPanel.scrollIntoView({ behavior: "smooth", block: "start" });
    detailContent.replaceChildren();
    const loading = document.createElement("div");
    loading.className = "state-card state-loading";
    const spinner = document.createElement("span");
    spinner.className = "state-spinner";
    spinner.setAttribute("aria-hidden", "true");
    const text = document.createElement("p");
    text.textContent = "Loading ticket details...";
    loading.append(spinner, text);
    detailContent.append(loading);
    try {
      const ticket = await apiRequest(`/tickets/${encodeURIComponent(ticketId)}`);
      if (typeof ticket.id !== "string" || typeof ticket.subject !== "string" ||
          typeof ticket.message !== "string" || typeof ticket.status !== "string") {
        throw new Error("SupportSphere returned incomplete ticket details.");
      }
      const fields = document.createElement("dl");
      fields.className = "detail-grid";
      addDefinition(fields, "Ticket ID", ticket.id);
      addDefinition(fields, "Customer", ticket.customer_name);
      addDefinition(fields, "Email", ticket.customer_email);
      addDefinition(fields, "Status", ticket.status.replaceAll("_", " "));
      addDefinition(fields, "Priority", ticket.priority);
      addDefinition(fields, "Created", formatDate(ticket.created_at));
      addDefinition(fields, "Last updated", formatDate(ticket.updated_at));
      addDefinition(fields, "Assigned to", ticket.assigned_to);
      addDefinition(fields, "Escalated at", ticket.escalated_at ? formatDate(ticket.escalated_at) : null);
      const message = document.createElement("section");
      message.className = "detail-message";
      const heading = document.createElement("h3");
      heading.textContent = "Issue details";
      const body = document.createElement("p");
      body.textContent = ticket.message;
      message.append(heading, body);
      detailContent.replaceChildren(fields, message);
    } catch (error) {
      const errorMessage = document.createElement("p");
      errorMessage.className = "feedback-error";
      errorMessage.setAttribute("role", "alert");
      errorMessage.textContent = error instanceof Error
        ? error.message
        : "Ticket details could not be loaded. Please try again.";
      detailContent.replaceChildren(errorMessage);
    }
  }

  refreshButton.addEventListener("click", () => fetchTickets(true));
  statusFilter.addEventListener("change", () => fetchTickets(true));
  closeDetailButton.addEventListener("click", () => {
    detailPanel.hidden = true;
    detailContent.replaceChildren();
  });
  fetchTickets();
}

document.addEventListener("DOMContentLoaded", () => {
  initializeChat();
  initializeDashboard();
});
