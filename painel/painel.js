const byId = (id) => document.getElementById(id);
const currency = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const localTime = new Intl.DateTimeFormat("pt-BR", {
  timeZone: "America/Campo_Grande",
  dateStyle: "short",
  timeStyle: "short",
});
const statuses = {
  assigned: "Atribuída", completed: "Concluída", cancelled: "Cancelada",
  pending: "Aguardando pagamento", approved: "Confirmada",
};

let dashboard;
let tripRequestKey;
const purchaseKeys = new Map();

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function notice(text = "", error = false) {
  const area = byId("notice");
  area.textContent = text;
  area.hidden = !text;
  area.classList.toggle("error", error);
  if (error) area.scrollIntoView({ block: "nearest" });
}

async function api(path, data) {
  const options = { cache: "no-store" };
  if (data !== undefined) {
    options.method = "POST";
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(data);
  }
  const response = await fetch("/api/" + path, options);
  if (!response.headers.get("Content-Type")?.includes("application/json")) {
    throw new Error("O painel não respondeu. Tente novamente em instantes.");
  }
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.detail || "Tente novamente.");
    error.code = response.status;
    throw error;
  }
  return result;
}

function report(error) {
  notice(error instanceof TypeError ? "Falha na conexão. Confira a internet e tente novamente." : error.message, true);
}

function showScreen(screen) {
  for (const id of ["login", "signup", "registration-status", "change", "dashboard"]) {
    byId(id).hidden = id !== screen;
  }
  byId("logout").hidden = screen === "login" || screen === "signup";
}

function showPublicScreen() {
  showScreen(location.hash === "#cadastro" ? "signup" : "login");
}

const registrationTexts = {
  pending: ["Cadastro em análise",
    "A equipe vai analisar seus dados. Depois da aprovação, você poderá comprar créditos e receber viagens."],
  rejected: ["Cadastro recusado", "Fale com o atendimento do Vai da Gente para esclarecer a decisão."],
  suspended: ["Acesso suspenso", "Seu acesso ao painel foi suspenso. Fale com o atendimento do Vai da Gente."],
};

function showRegistration(status) {
  const [title, explanation] = registrationTexts[status] || registrationTexts.rejected;
  byId("registration-title").textContent = title;
  byId("registration-explanation").textContent = explanation;
  showScreen("registration-status");
}

async function refresh() {
  try {
    dashboard = await api("dashboard");
  } catch (error) {
    if (error.code !== 401) throw error;
    dashboard = null;
    showPublicScreen();
    return;
  }
  if (dashboard.profile.registration_status !== "active") {
    showRegistration(dashboard.profile.registration_status);
    return;
  }
  if (dashboard.profile.change_password) {
    byId("back").hidden = true;
    showScreen("change");
    return;
  }
  renderDashboard();
  showScreen("dashboard");
}

function money(cents) {
  return currency.format(cents / 100);
}

function cents(amount) {
  const match = amount.trim().match(/^(\d{1,6})(?:[.,](\d{1,2}))?$/);
  if (!match) throw new Error("Digite o valor em reais, por exemplo 10,00.");
  return Number(match[1]) * 100 + Number((match[2] || "").padEnd(2, "0"));
}

function card(title, details, status) {
  const item = element("article", undefined, "record");
  item.append(element("h3", title));
  if (status) item.append(element("span", statuses[status], "status " + status));
  for (const detail of details.filter(Boolean)) item.append(element("p", detail));
  return item;
}

function list(id, values, render, emptyMessage) {
  byId(id).replaceChildren(...(values.length ? values.map(render) : [element("p", emptyMessage, "hint")]));
}

function action(label, handler, className = "secondary") {
  const button = element("button", label, className);
  button.type = "button";
  button.addEventListener("click", () => run(button, handler));
  return button;
}

async function run(control, handler) {
  control.disabled = true;
  notice();
  try {
    await handler();
  } catch (error) {
    report(error);
  } finally {
    control.disabled = false;
  }
}

function onForm(form, handler) {
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    run(event.submitter, () => handler(data));
  });
}

async function mutate(path, data, message) {
  const result = await api(path, data);
  await refresh();
  notice(message);
  return result;
}

function renderTrip(trip, admin) {
  const item = card("#" + trip.id + " · " + trip.origin + " → " + trip.destination, [
    trip.vehicle + (admin ? " · " + trip.driver_name : ""),
    trip.scheduled_at ? localTime.format(new Date(trip.scheduled_at)) + " em Miranda" : "Assim que possível",
    trip.notes,
  ], trip.status);
  if (trip.status === "assigned") {
    const actions = element("div", undefined, "record-actions");
    actions.append(action("Concluir viagem", async () => {
      if (window.confirm("Concluir a viagem #" + trip.id + " e descontar 1 crédito reservado?")) {
        await mutate("trips/" + trip.id + "/complete", {}, "Viagem concluída. O crédito reservado foi descontado.");
      }
    }, "primary"));
    if (admin) actions.append(action("Cancelar viagem", async () => {
      if (window.confirm("Cancelar a viagem #" + trip.id + " e liberar o crédito?")) {
        await mutate("trips/" + trip.id + "/cancel", {}, "Viagem cancelada. O crédito voltou ao saldo.");
      }
    }));
    item.append(actions);
  }
  return item;
}

function renderPackage(pack, admin, shopOpen) {
  const item = card(pack.name, [pack.credits + " crédito(s) · " + money(pack.price_cents)]);
  if (admin && pack.active) {
    item.append(action("Retirar da loja", async () => {
      if (window.confirm("Retirar o pacote " + pack.name + " da loja?")) {
        await mutate("packages/" + pack.id + "/disable", {}, "Pacote retirado da loja.");
      }
    }));
  } else if (admin) {
    item.append(element("p", "Fora da loja", "hint"));
  } else if (shopOpen) {
    item.append(action("Pedir pacote", async () => {
      if (!window.confirm("Criar pedido de " + pack.credits + " crédito(s) por " + money(pack.price_cents) + "?")) return;
      if (!purchaseKeys.has(pack.id)) purchaseKeys.set(pack.id, crypto.randomUUID());
      const result = await api("purchases", { package_id: pack.id, request_key: purchaseKeys.get(pack.id) });
      await refresh();
      purchaseKeys.delete(pack.id);
      notice("Pedido #" + result.id + " criado. Confira o valor e a chave Pix em Compras.");
      byId("purchase-" + result.id)?.scrollIntoView({ block: "nearest" });
    }, "primary"));
  }
  return item;
}

function labelInput(title, name, attrs) {
  const label = element("label", title);
  const input = element("input");
  input.name = name;
  input.required = true;
  Object.assign(input, attrs);
  label.append(input);
  return label;
}

function renderPurchase(purchase, admin) {
  const item = card("#" + purchase.id + " · " + purchase.package_name, [
    admin ? purchase.driver_name : "",
    purchase.credits + " crédito(s) · " + money(purchase.price_cents),
    !admin && purchase.pix_key ? "Chave Pix: " + purchase.pix_key : "",
    admin && purchase.payment_ref ? "Referência: " + purchase.payment_ref : "",
  ], purchase.status);
  item.id = "purchase-" + purchase.id;
  if (!admin && purchase.pix_key) {
    item.append(action("Copiar chave Pix", async () => {
      await navigator.clipboard.writeText(purchase.pix_key);
      notice("Chave Pix copiada. Confira o valor do pedido antes de pagar.");
    }));
  }
  if (admin && purchase.status === "pending") {
    const details = element("details");
    const form = element("form");
    form.append(
      labelInput("Valor recebido em reais", "received", { inputMode: "decimal", placeholder: "Ex. 10,00" }),
      labelInput("Referência bancária do Pix", "reference", { minLength: 6, maxLength: 80 }),
      element("button", "Confirmar recebimento", "primary"),
    );
    onForm(form, async (data) => {
      await mutate("purchases/" + purchase.id + "/approve", {
        reference: data.reference,
        confirmed_cents: cents(data.received),
      }, "Compra confirmada. Os créditos foram adicionados ao motorista.");
    });
    details.append(element("summary", "Conferir pagamento"), form);
    item.append(details, action("Cancelar pedido de compra", async () => {
      if (window.confirm("Cancelar o pedido #" + purchase.id + "? Confira antes se há Pix recebido.")) {
        await mutate("purchases/" + purchase.id + "/cancel", {}, "Pedido de compra cancelado.");
      }
    }));
  }
  return item;
}

function renderRegistration(registration) {
  const item = card(registration.name, [
    registration.username + " · " + registration.vehicle,
    "WhatsApp: +" + registration.whatsapp,
  ]);
  const actions = element("div", undefined, "record-actions");
  actions.append(
    action("Aprovar cadastro", async () => {
      await mutate("registrations/" + registration.id + "/approve", {}, "Cadastro aprovado. O motorista já pode acessar o painel.");
    }, "primary"),
    action("Recusar cadastro", async () => {
      if (window.confirm("Recusar o cadastro de " + registration.name + "?")) {
        await mutate("registrations/" + registration.id + "/reject", {}, "Cadastro recusado.");
      }
    }),
  );
  item.append(actions);
  return item;
}

function renderDriver(driver) {
  const item = card(driver.name, [
    driver.username + " · " + driver.vehicle,
    driver.available + " crédito(s) disponível(is)",
    driver.whatsapp ? "WhatsApp: +" + driver.whatsapp : "",
    driver.suspended ? "Acesso suspenso" : "",
  ]);
  item.append(driver.suspended
    ? action("Reativar acesso", async () => {
      await mutate("drivers/" + driver.id + "/reactivate", {}, "Acesso reativado. O motorista já pode entrar no painel.");
    })
    : action("Suspender acesso", async () => {
      if (window.confirm("Suspender o acesso de " + driver.name + "? Ele sai do painel e não recebe novas viagens.")) {
        await mutate("drivers/" + driver.id + "/suspend", {}, "Acesso suspenso.");
      }
    }));
  return item;
}

function renderDashboard() {
  const { profile, drivers = [], trips, packages, purchases, shop_open: shopOpen } = dashboard;
  const admin = profile.role === "admin";
  byId("screen-title").textContent = admin ? "Painel da administração" : "Painel do motorista";
  byId("greeting").textContent = admin ? "Corridas, motoristas e créditos" : profile.name + " · " + profile.vehicle;
  const values = admin
    ? [["Motoristas", drivers.length], ["Viagens atribuídas", dashboard.assigned_count],
      ["Compras pendentes", dashboard.pending_count]]
    : [["Disponíveis", dashboard.balance], ["Reservados", dashboard.reserved]];
  byId("metrics").replaceChildren(...values.map(([label, value]) => {
    const item = element("div");
    item.append(element("dt", label), element("dd", value));
    return item;
  }));

  const sections = ["trips", admin ? "drivers" : "", "shop", "purchases", admin ? "" : "statement"].filter(Boolean);
  byId("tabs").replaceChildren(...sections.map((id) => {
    const link = element("a", byId(id).querySelector("h2").textContent);
    link.href = "#" + id;
    return link;
  }));
  byId("drivers").hidden = byId("trip-create").hidden = byId("package-create").hidden = !admin;
  byId("statement").hidden = admin;
  byId("shop-note").textContent = shopOpen
    ? "1 crédito por viagem concluída. Cada trecho de ida ou volta conta como uma viagem."
    : "A loja ainda está fechada. Os pacotes ficam disponíveis para compra quando o Pix for configurado.";
  list("trip-list", trips, (trip) => renderTrip(trip, admin), "Nenhuma viagem atribuída.");
  list("package-list", packages, (pack) => renderPackage(pack, admin, shopOpen), "Nenhum pacote cadastrado.");
  list("purchase-list", purchases, (purchase) => renderPurchase(purchase, admin), "Nenhum pedido de compra.");

  if (admin) {
    const select = byId("driver-choice");
    const selected = select.value;
    select.replaceChildren(new Option("Selecione o motorista", ""), ...drivers.map((driver) => {
      const situation = driver.suspended ? "suspenso" : driver.available + " disponível(is)";
      const option = new Option(driver.name + " · " + driver.vehicle + " · " + situation, driver.id);
      option.disabled = driver.suspended || driver.available < 1;
      return option;
    }));
    if (Array.from(select.options).some((option) => option.value === selected && !option.disabled)) select.value = selected;
    list("registration-list", dashboard.registrations, renderRegistration, "Nenhum cadastro aguardando análise.");
    list("driver-list", drivers, renderDriver, "Cadastre um motorista para começar a atribuir viagens.");
  } else {
    list("entry-list", dashboard.entries, (entry) => card(
      entry.amount > 0 ? "+" + entry.amount + " crédito(s)" : "−1 crédito",
      [entry.purchase_id ? "Compra #" + entry.purchase_id : "Viagem #" + entry.trip_id],
    ), "Compras confirmadas e viagens concluídas aparecem no extrato.");
  }
}

onForm(byId("login-form"), async (data) => {
  await api("login", data);
  byId("login-form").reset();
  await refresh();
});
onForm(byId("signup-form"), async (data) => {
  await api("signup", data);
  byId("signup-form").reset();
  byId("login-form").elements.username.value = data.username.trim();
  history.replaceState(null, "", "/painel");
  showScreen("login");
  notice("Cadastro enviado. Entre para acompanhar a análise.");
});
onForm(byId("change-form"), async (data) => {
  await mutate("password", data, "Senha atualizada.");
  byId("change-form").reset();
});
onForm(byId("driver-form"), async (data) => {
  await mutate("drivers", data, "Motorista cadastrado. Entregue a senha temporária diretamente a ele.");
  byId("driver-form").reset();
});
onForm(byId("package-form"), async ({ name, credits, price }) => {
  await mutate("packages", { name, credits: Number(credits), price_cents: cents(price) }, "Pacote cadastrado.");
  byId("package-form").reset();
});
onForm(byId("trip-form"), async (data) => {
  tripRequestKey ||= crypto.randomUUID();
  await mutate("trips", {
    ...data, driver_id: Number(data.driver_id), scheduled_at: data.scheduled_at || null, request_key: tripRequestKey,
  }, "Viagem atribuída. Um crédito ficou reservado.");
  tripRequestKey = undefined;
  byId("trip-form").reset();
});

byId("logout").addEventListener("click", () => run(byId("logout"), async () => {
  await api("logout", {});
  dashboard = null;
  purchaseKeys.clear();
  tripRequestKey = undefined;
  for (const form of document.forms) form.reset();
  for (const id of ["trip-list", "driver-list", "registration-list", "package-list", "purchase-list", "entry-list"]) {
    byId(id).replaceChildren();
  }
  byId("driver-choice").replaceChildren();
  byId("greeting").textContent = "";
  byId("metrics").replaceChildren();
  history.replaceState(null, "", "/painel");
  showScreen("login");
}));
byId("refresh-registration").addEventListener("click", () => run(byId("refresh-registration"), refresh));
window.addEventListener("hashchange", () => {
  if (!dashboard) {
    notice();
    showPublicScreen();
  }
});
byId("open-change").addEventListener("click", () => {
  byId("back").hidden = false;
  showScreen("change");
});
byId("back").addEventListener("click", () => {
  byId("change-form").reset();
  showScreen("dashboard");
});

refresh().catch((error) => {
  showPublicScreen();
  report(error);
});
