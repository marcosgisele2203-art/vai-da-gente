const form = document.querySelector("#ride");
const outbound = document.querySelector("#outbound-options");
const rideDetails = document.querySelector("#ride-details");
const carOptions = document.querySelector("#car-options");
const roundtrip = document.querySelector("#roundtrip");
const returnOptions = document.querySelector("#return-options");
const departure = document.querySelector("#departure");
const returnTime = document.querySelector("#return-time");
const review = document.querySelector("#review");
const message = document.querySelector("#message");
const send = document.querySelector("#send");
const contact = document.querySelector("#contact");
const mode = document.querySelector("#mode");
const reviewHint = document.querySelector("#review-hint");
const copyStatus = document.querySelector("#copy-status");
const originInput = document.querySelector("#origin");
const destinationInput = document.querySelector("#destination");
const destinationSearch = document.querySelector("#find-destination");
const destinationHelp = document.querySelector("#destination-help");
const locationButton = document.querySelector("#use-location");
const locationStatus = document.querySelector("#location-status");
const mapActions = document.querySelector("#map-actions");
const mapOutbound = document.querySelector("#map-outbound");
const mapReturn = document.querySelector("#map-return");
const number = window.vaiDaGenteConfig.whatsappNumber;
const hasContact = /^55[1-9]\d(?:[2-5]\d{7}|9\d{8})$/.test(number);
const serviceArea = "Miranda, MS, Brasil";
const scheduleFormat = new Intl.DateTimeFormat("pt-BR", {
  dateStyle: "short",
  timeStyle: "short",
});

function whatsappLink(text) {
  return "https://wa.me/" + number + "?text=" + encodeURIComponent(text);
}

function mapsPlace(value) {
  const coordinates = /^[+-]?\d+(?:\.\d+)?\s*,\s*[+-]?\d+(?:\.\d+)?$/;
  const localAddress = /\bMiranda[\s,/–-]+(?:MS|Mato Grosso do Sul)\b/i;
  return coordinates.test(value) || localAddress.test(value) ? value : value + ", " + serviceArea;
}

function mapsRoute(origin, destination, vehicle) {
  const params = new URLSearchParams({
    api: "1",
    origin: mapsPlace(origin),
    destination: mapsPlace(destination),
    travelmode: vehicle === "Moto" ? "two-wheeler" : "driving",
  });
  const url = "https://www.google.com/maps/dir/?" + params;
  return url.length <= 2048 ? url : "";
}

function setMapLink(link, url) {
  if (url) link.href = url;
  else link.removeAttribute("href");
  link.hidden = !url;
}

if (hasContact) contact.href = whatsappLink("Olá! Gostaria de pedir uma corrida pelo Vai da Gente.");

function syncConnection() {
  const online = navigator.onLine;
  contact.hidden = send.hidden = !hasContact || !online;
  mapActions.hidden = !online || (mapOutbound.hidden && mapReturn.hidden);
  destinationSearch.hidden = destinationHelp.hidden = !online;
  reviewHint.textContent = online ? "O atendimento confirma o preço e a disponibilidade pelo WhatsApp."
    : "Você está sem conexão. Copie o pedido e envie quando estiver online.";
  if (!online) {
    mode.textContent = "Sem conexão. Você pode preparar e copiar o pedido agora.";
  } else {
    mode.textContent = hasContact
      ? "Você confere a mensagem antes de abrir o WhatsApp."
      : "Modo de teste. Você pode copiar a mensagem do pedido.";
  }
}

window.addEventListener("online", syncConnection);
window.addEventListener("offline", syncConnection);
syncConnection();

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("./sw.js").catch(() => {
    // A versão web continua disponível quando o navegador bloqueia a instalação.
  });
}

function syncSchedule() {
  rideDetails.hidden = carOptions.disabled = form.elements.vehicle.value !== "Carro";
  outbound.disabled = outbound.hidden = form.elements.timing.value !== "scheduled";
  returnOptions.disabled = returnOptions.hidden = !roundtrip.checked;
}

function validateRequest() {
  for (const input of [form.elements.origin, form.elements.destination]) {
    input.setCustomValidity(input.value.trim() ? "" : "Informe um endereço ou ponto conhecido.");
  }

  const now = Date.now();
  const leavesAt = outbound.disabled ? now : new Date(departure.value).getTime();
  const returnsAt = new Date(returnTime.value).getTime();
  departure.setCustomValidity(leavesAt < now ? "Escolha um horário futuro para a ida." : "");
  returnTime.setCustomValidity(
    returnsAt <= Math.max(leavesAt || now, now) ? "Escolha um horário posterior ao da ida." : ""
  );
}

carOptions.addEventListener("invalid", () => {
  rideDetails.open = true;
}, true);

let locationRequest = 0;

originInput.addEventListener("input", () => {
  locationRequest += 1;
  locationButton.disabled = false;
  locationStatus.textContent = "";
});

locationButton.addEventListener("click", () => {
  if (!window.isSecureContext || !navigator.geolocation) {
    locationStatus.textContent = "A localização não está disponível aqui. Digite sua saída.";
    return;
  }

  const request = ++locationRequest;
  locationButton.disabled = true;
  locationStatus.textContent = "Buscando sua localização…";
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => {
      if (request !== locationRequest) return;
      originInput.value = coords.latitude.toFixed(6) + "," + coords.longitude.toFixed(6);
      validateRequest();
      locationButton.disabled = false;
      locationStatus.textContent = "Localização adicionada à saída. Confira o ponto no Google Maps antes de enviar.";
    },
    (error) => {
      if (request !== locationRequest) return;
      locationButton.disabled = false;
      locationStatus.textContent = error.code === 1
        ? "A localização foi bloqueada. Permita o acesso no navegador ou digite sua saída."
        : "Não foi possível encontrar sua localização. Tente novamente ou digite sua saída.";
    },
    { enableHighAccuracy: true, timeout: 10000 },
  );
});

function syncDestinationSearch() {
  const query = destinationInput.value.trim();
  const params = new URLSearchParams({ api: "1", query: query ? mapsPlace(query) : serviceArea });
  destinationSearch.href = "https://www.google.com/maps/search/?" + params;
}

destinationInput.addEventListener("input", syncDestinationSearch);
window.addEventListener("pageshow", syncDestinationSearch);
syncDestinationSearch();

form.addEventListener("input", () => {
  syncSchedule();
  validateRequest();
});
window.addEventListener("pageshow", syncSchedule);

form.addEventListener("submit", (event) => {
  event.preventDefault();
  validateRequest();
  if (!form.reportValidity()) return;

  const data = new FormData(form);
  const origin = data.get("origin").trim();
  const destination = data.get("destination").trim();
  const reference = data.get("reference").trim();
  const vehicle = data.get("vehicle");
  const outboundUrl = mapsRoute(origin, destination, vehicle);
  let returnUrl = "";
  const luggage = data.get("luggage")?.trim();
  const lines = [
    "Olá! Quero solicitar uma corrida pelo Vai da Gente.",
    "",
    "IDA · " + vehicle,
    "Saída: " + origin,
    "Destino: " + destination,
    "Horário: " + (outbound.disabled ? "Assim que possível" : scheduleFormat.format(new Date(departure.value))),
  ];
  if (reference) lines.push("Referência da ida: " + reference);
  if (vehicle === "Carro") {
    lines.push("Passageiros na ida: " + data.get("passengers"));
    if (luggage) lines.push("Bagagem na ida: " + luggage);
  } else {
    lines.push("Passageiros na ida: 1");
  }
  if (!returnOptions.disabled) {
    const returnVehicle = data.get("return-vehicle") || vehicle;
    returnUrl = mapsRoute(destination, origin, returnVehicle);
    lines.push(
      "",
      "VOLTA · " + returnVehicle,
      "Saída: " + destination,
      "Destino: " + origin,
      "Horário: " + scheduleFormat.format(new Date(returnTime.value)),
    );
  }
  lines.push("", "Podem informar o valor e a disponibilidade?");
  if (outboundUrl) lines.push("", "Google Maps (ida): " + outboundUrl);
  if (returnUrl) lines.push("", "Google Maps (volta): " + returnUrl);
  setMapLink(mapOutbound, outboundUrl);
  setMapLink(mapReturn, returnUrl);
  message.value = lines.join("\n");
  message.rows = Math.min(lines.length + 2, 17);
  if (hasContact) send.href = whatsappLink(message.value);
  syncConnection();
  copyStatus.textContent = "";
  review.showModal();
});

document.querySelector("#copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(message.value);
    copyStatus.textContent = "Mensagem copiada.";
  } catch {
    message.focus();
    message.select();
    copyStatus.textContent = "Texto selecionado. Use a opção de copiar do seu dispositivo.";
  }
});
