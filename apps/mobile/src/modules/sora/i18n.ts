import type { Locale } from "../../i18n";

const PT_BR = {
  "soraAdmin.title": "Gestão da SORA IA",
  "soraAdmin.subtitle":
    "Resumo, simulador de WhatsApp e créditos de aniversário.",
  "soraAdmin.back": "← Voltar",
  "soraAdmin.badge": "Gestão",
  "soraAdmin.retry": "Tentar novamente",
  "soraAdmin.loadError": "Não foi possível carregar os dados da SORA IA.",
  "soraAdmin.restricted.title": "Acesso restrito",
  "soraAdmin.restricted.message":
    "Somente dono/gestor ou administrador pode gerenciar a SORA IA.",

  "soraAdmin.summary.title": "Resumo de hoje",
  "soraAdmin.summary.agentLabel": "AGENTE",
  "soraAdmin.summary.agentNote": "Atendimento automático 24/7",
  "soraAdmin.summary.openLabel": "ABERTAS",
  "soraAdmin.summary.openNote": "Atendidas pela SORA IA",
  "soraAdmin.summary.humanLabel": "HUMANO",
  "soraAdmin.summary.humanNote": "Aguardando a equipe",
  "soraAdmin.summary.approvalsLabel": "APROVAÇÕES",
  "soraAdmin.summary.approvalsNote": "Exceções aguardando decisão",
  "soraAdmin.summary.messagesLabel": "MENSAGENS",
  "soraAdmin.summary.messagesNote": "{count} agendamento(s) hoje",

  "soraAdmin.simulator.title": "Simulador de WhatsApp",
  "soraAdmin.simulator.subtitle":
    "Teste o atendimento sem enviar uma mensagem real pelo WhatsApp.",
  "soraAdmin.simulator.mock": "simulação",
  "soraAdmin.simulator.phoneLabel": "Telefone",
  "soraAdmin.simulator.phonePlaceholder": "11999999999",
  "soraAdmin.simulator.messageLabel": "Mensagem",
  "soraAdmin.simulator.messagePlaceholder": "Olá, quero agendar um horário",
  "soraAdmin.simulator.send": "Enviar simulação",
  "soraAdmin.simulator.sending": "Simulando…",
  "soraAdmin.simulator.replyTitle": "Resposta da SORA IA",
  "soraAdmin.simulator.hint":
    "Use um telefone existente para testar “meus agendamentos” ou um novo para testar saudação, preços e link mágico.",
  "soraAdmin.simulator.error": "Não foi possível simular a mensagem.",

  "soraAdmin.validation.phoneRequired": "Informe o telefone para simular.",
  "soraAdmin.validation.phoneLength":
    "O telefone deve ter entre 10 e 20 caracteres.",
  "soraAdmin.validation.messageRequired": "Informe a mensagem para simular.",
  "soraAdmin.validation.messageTooLong":
    "A mensagem deve ter no máximo 2000 caracteres.",

  "soraAdmin.credits.title": "Créditos de aniversário",
  "soraAdmin.credits.subtitle":
    "Créditos gerados neste ano e geração para aniversariantes dos próximos 7 dias.",
  "soraAdmin.credits.run": "Gerar créditos",
  "soraAdmin.credits.running": "Gerando…",
  "soraAdmin.credits.empty":
    "Nenhum crédito de aniversário gerado neste ano. Configure o valor em Configurações.",
  "soraAdmin.credits.validUntil": "Válido até {date} · usado {used}",
  "soraAdmin.credits.created": "{count} crédito(s) gerado(s) · {amount}",
  "soraAdmin.credits.noneNew": "Nenhum novo aniversariante para creditar.",
  "soraAdmin.credits.error":
    "Não foi possível gerar os créditos de aniversário.",

  "soraAdmin.intent.booking": "Agendamento",
  "soraAdmin.intent.my_appointments": "Meus agendamentos",
  "soraAdmin.intent.prices": "Preços",
  "soraAdmin.intent.human": "Atendimento humano",
  "soraAdmin.intent.takeover": "Atendimento humano",
  "soraAdmin.intent.greeting": "Saudação",
  "soraAdmin.intent.guardrail": "Proteção",
  "soraAdmin.intent.fallback": "Dúvida",
  "soraAdmin.intent.approval": "Aprovação",
  "soraAdmin.intent.policy": "Política",
  "soraAdmin.intent.location": "Endereço",

  "soraAdmin.status.OPEN": "SORA IA",
  "soraAdmin.status.HUMAN": "Atendimento humano",
  "soraAdmin.status.CLOSED": "Encerrada",
};

export type SoraAdminMessageKey = keyof typeof PT_BR;

const EN_US: Record<SoraAdminMessageKey, string> = {
  "soraAdmin.title": "SORA AI Management",
  "soraAdmin.subtitle":
    "Summary, WhatsApp simulator and birthday credits.",
  "soraAdmin.back": "← Back",
  "soraAdmin.badge": "Management",
  "soraAdmin.retry": "Try again",
  "soraAdmin.loadError": "Could not load SORA AI data.",
  "soraAdmin.restricted.title": "Restricted access",
  "soraAdmin.restricted.message":
    "Only the owner/manager or an administrator can manage SORA AI.",

  "soraAdmin.summary.title": "Today's summary",
  "soraAdmin.summary.agentLabel": "AGENT",
  "soraAdmin.summary.agentNote": "Automated service 24/7",
  "soraAdmin.summary.openLabel": "OPEN",
  "soraAdmin.summary.openNote": "Handled by SORA AI",
  "soraAdmin.summary.humanLabel": "HUMAN",
  "soraAdmin.summary.humanNote": "Waiting for the team",
  "soraAdmin.summary.approvalsLabel": "APPROVALS",
  "soraAdmin.summary.approvalsNote": "Exceptions awaiting decision",
  "soraAdmin.summary.messagesLabel": "MESSAGES",
  "soraAdmin.summary.messagesNote": "{count} appointment(s) today",

  "soraAdmin.simulator.title": "WhatsApp simulator",
  "soraAdmin.simulator.subtitle":
    "Test the service without sending a real WhatsApp message.",
  "soraAdmin.simulator.mock": "simulation",
  "soraAdmin.simulator.phoneLabel": "Phone",
  "soraAdmin.simulator.phonePlaceholder": "11999999999",
  "soraAdmin.simulator.messageLabel": "Message",
  "soraAdmin.simulator.messagePlaceholder": "Hi, I want to book an appointment",
  "soraAdmin.simulator.send": "Send simulation",
  "soraAdmin.simulator.sending": "Simulating…",
  "soraAdmin.simulator.replyTitle": "SORA AI reply",
  "soraAdmin.simulator.hint":
    "Use an existing phone to test “my appointments” or a new one to test greetings, prices and magic link.",
  "soraAdmin.simulator.error": "Could not simulate the message.",

  "soraAdmin.validation.phoneRequired": "Enter the phone to simulate.",
  "soraAdmin.validation.phoneLength":
    "Phone must be between 10 and 20 characters.",
  "soraAdmin.validation.messageRequired": "Enter the message to simulate.",
  "soraAdmin.validation.messageTooLong":
    "Message must be at most 2000 characters.",

  "soraAdmin.credits.title": "Birthday credits",
  "soraAdmin.credits.subtitle":
    "Credits generated this year and generation for birthdays in the next 7 days.",
  "soraAdmin.credits.run": "Generate credits",
  "soraAdmin.credits.running": "Generating…",
  "soraAdmin.credits.empty":
    "No birthday credits generated this year. Configure the amount in Settings.",
  "soraAdmin.credits.validUntil": "Valid until {date} · used {used}",
  "soraAdmin.credits.created": "{count} credit(s) generated · {amount}",
  "soraAdmin.credits.noneNew": "No new birthdays to credit.",
  "soraAdmin.credits.error": "Could not generate birthday credits.",

  "soraAdmin.intent.booking": "Booking",
  "soraAdmin.intent.my_appointments": "My appointments",
  "soraAdmin.intent.prices": "Prices",
  "soraAdmin.intent.human": "Human service",
  "soraAdmin.intent.takeover": "Human service",
  "soraAdmin.intent.greeting": "Greeting",
  "soraAdmin.intent.guardrail": "Guardrail",
  "soraAdmin.intent.fallback": "Question",
  "soraAdmin.intent.approval": "Approval",
  "soraAdmin.intent.policy": "Policy",
  "soraAdmin.intent.location": "Address",

  "soraAdmin.status.OPEN": "SORA AI",
  "soraAdmin.status.HUMAN": "Human service",
  "soraAdmin.status.CLOSED": "Closed",
};

const ES_ES: Record<SoraAdminMessageKey, string> = {
  "soraAdmin.title": "Gestión de SORA IA",
  "soraAdmin.subtitle":
    "Resumen, simulador de WhatsApp y créditos de cumpleaños.",
  "soraAdmin.back": "← Volver",
  "soraAdmin.badge": "Gestión",
  "soraAdmin.retry": "Intentar de nuevo",
  "soraAdmin.loadError": "No se pudieron cargar los datos de SORA IA.",
  "soraAdmin.restricted.title": "Acceso restringido",
  "soraAdmin.restricted.message":
    "Solo el dueño/gestor o un administrador puede gestionar SORA IA.",

  "soraAdmin.summary.title": "Resumen de hoy",
  "soraAdmin.summary.agentLabel": "AGENTE",
  "soraAdmin.summary.agentNote": "Atención automática 24/7",
  "soraAdmin.summary.openLabel": "ABIERTAS",
  "soraAdmin.summary.openNote": "Atendidas por SORA IA",
  "soraAdmin.summary.humanLabel": "HUMANO",
  "soraAdmin.summary.humanNote": "Esperando al equipo",
  "soraAdmin.summary.approvalsLabel": "APROBACIONES",
  "soraAdmin.summary.approvalsNote": "Excepciones esperando decisión",
  "soraAdmin.summary.messagesLabel": "MENSAJES",
  "soraAdmin.summary.messagesNote": "{count} cita(s) hoy",

  "soraAdmin.simulator.title": "Simulador de WhatsApp",
  "soraAdmin.simulator.subtitle":
    "Prueba la atención sin enviar un mensaje real por WhatsApp.",
  "soraAdmin.simulator.mock": "simulación",
  "soraAdmin.simulator.phoneLabel": "Teléfono",
  "soraAdmin.simulator.phonePlaceholder": "11999999999",
  "soraAdmin.simulator.messageLabel": "Mensaje",
  "soraAdmin.simulator.messagePlaceholder":
    "Hola, quiero reservar un horario",
  "soraAdmin.simulator.send": "Enviar simulación",
  "soraAdmin.simulator.sending": "Simulando…",
  "soraAdmin.simulator.replyTitle": "Respuesta de SORA IA",
  "soraAdmin.simulator.hint":
    "Usa un teléfono existente para probar “mis citas” o uno nuevo para probar saludo, precios y enlace mágico.",
  "soraAdmin.simulator.error": "No se pudo simular el mensaje.",

  "soraAdmin.validation.phoneRequired": "Informa el teléfono para simular.",
  "soraAdmin.validation.phoneLength":
    "El teléfono debe tener entre 10 y 20 caracteres.",
  "soraAdmin.validation.messageRequired": "Informa el mensaje para simular.",
  "soraAdmin.validation.messageTooLong":
    "El mensaje debe tener como máximo 2000 caracteres.",

  "soraAdmin.credits.title": "Créditos de cumpleaños",
  "soraAdmin.credits.subtitle":
    "Créditos generados este año y generación para cumpleañeros de los próximos 7 días.",
  "soraAdmin.credits.run": "Generar créditos",
  "soraAdmin.credits.running": "Generando…",
  "soraAdmin.credits.empty":
    "Ningún crédito de cumpleaños generado este año. Configura el valor en Configuración.",
  "soraAdmin.credits.validUntil": "Válido hasta {date} · usado {used}",
  "soraAdmin.credits.created": "{count} crédito(s) generado(s) · {amount}",
  "soraAdmin.credits.noneNew": "Ningún cumpleañero nuevo para acreditar.",
  "soraAdmin.credits.error":
    "No se pudieron generar los créditos de cumpleaños.",

  "soraAdmin.intent.booking": "Reserva",
  "soraAdmin.intent.my_appointments": "Mis citas",
  "soraAdmin.intent.prices": "Precios",
  "soraAdmin.intent.human": "Atención humana",
  "soraAdmin.intent.takeover": "Atención humana",
  "soraAdmin.intent.greeting": "Saludo",
  "soraAdmin.intent.guardrail": "Guardrail",
  "soraAdmin.intent.fallback": "Duda",
  "soraAdmin.intent.approval": "Aprobación",
  "soraAdmin.intent.policy": "Política",
  "soraAdmin.intent.location": "Dirección",

  "soraAdmin.status.OPEN": "SORA IA",
  "soraAdmin.status.HUMAN": "Atención humana",
  "soraAdmin.status.CLOSED": "Cerrada",
};

export const SORA_ADMIN_MESSAGES: Record<
  Locale,
  Record<SoraAdminMessageKey, string>
> = {
  "pt-BR": PT_BR,
  "en-US": EN_US,
  "es-ES": ES_ES,
};

export function translateSoraAdmin(
  locale: Locale,
  key: SoraAdminMessageKey,
  values?: Record<string, string | number>,
): string {
  const dictionary =
    SORA_ADMIN_MESSAGES[locale] ?? SORA_ADMIN_MESSAGES["pt-BR"];
  const template =
    dictionary[key] ?? SORA_ADMIN_MESSAGES["pt-BR"][key] ?? key;
  if (!values) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) =>
    Object.prototype.hasOwnProperty.call(values, name)
      ? String(values[name])
      : match,
  );
}
