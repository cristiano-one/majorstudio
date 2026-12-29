import type { Locale } from "../../i18n";

const PT_BR = {
  "majorAdmin.title": "Gestão da MAJOR IA",
  "majorAdmin.subtitle":
    "Resumo, simulador de WhatsApp e créditos de aniversário.",
  "majorAdmin.back": "← Voltar",
  "majorAdmin.badge": "Gestão",
  "majorAdmin.retry": "Tentar novamente",
  "majorAdmin.loadError": "Não foi possível carregar os dados da MAJOR IA.",
  "majorAdmin.restricted.title": "Acesso restrito",
  "majorAdmin.restricted.message":
    "Somente dono/gestor ou administrador pode gerenciar a MAJOR IA.",

  "majorAdmin.summary.title": "Resumo de hoje",
  "majorAdmin.summary.agentLabel": "AGENTE",
  "majorAdmin.summary.agentNote": "Atendimento automático 24/7",
  "majorAdmin.summary.openLabel": "ABERTAS",
  "majorAdmin.summary.openNote": "Atendidas pela MAJOR IA",
  "majorAdmin.summary.humanLabel": "HUMANO",
  "majorAdmin.summary.humanNote": "Aguardando a equipe",
  "majorAdmin.summary.approvalsLabel": "APROVAÇÕES",
  "majorAdmin.summary.approvalsNote": "Exceções aguardando decisão",
  "majorAdmin.summary.messagesLabel": "MENSAGENS",
  "majorAdmin.summary.messagesNote": "{count} agendamento(s) hoje",

  "majorAdmin.simulator.title": "Simulador de WhatsApp",
  "majorAdmin.simulator.subtitle":
    "Teste o atendimento sem enviar uma mensagem real pelo WhatsApp.",
  "majorAdmin.simulator.mock": "simulação",
  "majorAdmin.simulator.phoneLabel": "Telefone",
  "majorAdmin.simulator.phonePlaceholder": "11999999999",
  "majorAdmin.simulator.messageLabel": "Mensagem",
  "majorAdmin.simulator.messagePlaceholder": "Olá, quero agendar um horário",
  "majorAdmin.simulator.send": "Enviar simulação",
  "majorAdmin.simulator.sending": "Simulando…",
  "majorAdmin.simulator.replyTitle": "Resposta da MAJOR IA",
  "majorAdmin.simulator.hint":
    "Use um telefone existente para testar “meus agendamentos” ou um novo para testar saudação, preços e link mágico.",
  "majorAdmin.simulator.error": "Não foi possível simular a mensagem.",

  "majorAdmin.validation.phoneRequired": "Informe o telefone para simular.",
  "majorAdmin.validation.phoneLength":
    "O telefone deve ter entre 10 e 20 caracteres.",
  "majorAdmin.validation.messageRequired": "Informe a mensagem para simular.",
  "majorAdmin.validation.messageTooLong":
    "A mensagem deve ter no máximo 2000 caracteres.",

  "majorAdmin.credits.title": "Créditos de aniversário",
  "majorAdmin.credits.subtitle":
    "Créditos gerados neste ano e geração para aniversariantes dos próximos 7 dias.",
  "majorAdmin.credits.run": "Gerar créditos",
  "majorAdmin.credits.running": "Gerando…",
  "majorAdmin.credits.empty":
    "Nenhum crédito de aniversário gerado neste ano. Configure o valor em Configurações.",
  "majorAdmin.credits.validUntil": "Válido até {date} · usado {used}",
  "majorAdmin.credits.created": "{count} crédito(s) gerado(s) · {amount}",
  "majorAdmin.credits.noneNew": "Nenhum novo aniversariante para creditar.",
  "majorAdmin.credits.error":
    "Não foi possível gerar os créditos de aniversário.",

  "majorAdmin.intent.booking": "Agendamento",
  "majorAdmin.intent.my_appointments": "Meus agendamentos",
  "majorAdmin.intent.prices": "Preços",
  "majorAdmin.intent.human": "Atendimento humano",
  "majorAdmin.intent.takeover": "Atendimento humano",
  "majorAdmin.intent.greeting": "Saudação",
  "majorAdmin.intent.guardrail": "Proteção",
  "majorAdmin.intent.fallback": "Dúvida",
  "majorAdmin.intent.approval": "Aprovação",
  "majorAdmin.intent.policy": "Política",
  "majorAdmin.intent.location": "Endereço",

  "majorAdmin.status.OPEN": "MAJOR IA",
  "majorAdmin.status.HUMAN": "Atendimento humano",
  "majorAdmin.status.CLOSED": "Encerrada",
};

export type MajorAdminMessageKey = keyof typeof PT_BR;

const EN_US: Record<MajorAdminMessageKey, string> = {
  "majorAdmin.title": "MAJOR AI Management",
  "majorAdmin.subtitle":
    "Summary, WhatsApp simulator and birthday credits.",
  "majorAdmin.back": "← Back",
  "majorAdmin.badge": "Management",
  "majorAdmin.retry": "Try again",
  "majorAdmin.loadError": "Could not load MAJOR AI data.",
  "majorAdmin.restricted.title": "Restricted access",
  "majorAdmin.restricted.message":
    "Only the owner/manager or an administrator can manage MAJOR AI.",

  "majorAdmin.summary.title": "Today's summary",
  "majorAdmin.summary.agentLabel": "AGENT",
  "majorAdmin.summary.agentNote": "Automated service 24/7",
  "majorAdmin.summary.openLabel": "OPEN",
  "majorAdmin.summary.openNote": "Handled by MAJOR AI",
  "majorAdmin.summary.humanLabel": "HUMAN",
  "majorAdmin.summary.humanNote": "Waiting for the team",
  "majorAdmin.summary.approvalsLabel": "APPROVALS",
  "majorAdmin.summary.approvalsNote": "Exceptions awaiting decision",
  "majorAdmin.summary.messagesLabel": "MESSAGES",
  "majorAdmin.summary.messagesNote": "{count} appointment(s) today",

  "majorAdmin.simulator.title": "WhatsApp simulator",
  "majorAdmin.simulator.subtitle":
    "Test the service without sending a real WhatsApp message.",
  "majorAdmin.simulator.mock": "simulation",
  "majorAdmin.simulator.phoneLabel": "Phone",
  "majorAdmin.simulator.phonePlaceholder": "11999999999",
  "majorAdmin.simulator.messageLabel": "Message",
  "majorAdmin.simulator.messagePlaceholder": "Hi, I want to book an appointment",
  "majorAdmin.simulator.send": "Send simulation",
  "majorAdmin.simulator.sending": "Simulating…",
  "majorAdmin.simulator.replyTitle": "MAJOR AI reply",
  "majorAdmin.simulator.hint":
    "Use an existing phone to test “my appointments” or a new one to test greetings, prices and magic link.",
  "majorAdmin.simulator.error": "Could not simulate the message.",

  "majorAdmin.validation.phoneRequired": "Enter the phone to simulate.",
  "majorAdmin.validation.phoneLength":
    "Phone must be between 10 and 20 characters.",
  "majorAdmin.validation.messageRequired": "Enter the message to simulate.",
  "majorAdmin.validation.messageTooLong":
    "Message must be at most 2000 characters.",

  "majorAdmin.credits.title": "Birthday credits",
  "majorAdmin.credits.subtitle":
    "Credits generated this year and generation for birthdays in the next 7 days.",
  "majorAdmin.credits.run": "Generate credits",
  "majorAdmin.credits.running": "Generating…",
  "majorAdmin.credits.empty":
    "No birthday credits generated this year. Configure the amount in Settings.",
  "majorAdmin.credits.validUntil": "Valid until {date} · used {used}",
  "majorAdmin.credits.created": "{count} credit(s) generated · {amount}",
  "majorAdmin.credits.noneNew": "No new birthdays to credit.",
  "majorAdmin.credits.error": "Could not generate birthday credits.",

  "majorAdmin.intent.booking": "Booking",
  "majorAdmin.intent.my_appointments": "My appointments",
  "majorAdmin.intent.prices": "Prices",
  "majorAdmin.intent.human": "Human service",
  "majorAdmin.intent.takeover": "Human service",
  "majorAdmin.intent.greeting": "Greeting",
  "majorAdmin.intent.guardrail": "Guardrail",
  "majorAdmin.intent.fallback": "Question",
  "majorAdmin.intent.approval": "Approval",
  "majorAdmin.intent.policy": "Policy",
  "majorAdmin.intent.location": "Address",

  "majorAdmin.status.OPEN": "MAJOR AI",
  "majorAdmin.status.HUMAN": "Human service",
  "majorAdmin.status.CLOSED": "Closed",
};

const ES_ES: Record<MajorAdminMessageKey, string> = {
  "majorAdmin.title": "Gestión de MAJOR IA",
  "majorAdmin.subtitle":
    "Resumen, simulador de WhatsApp y créditos de cumpleaños.",
  "majorAdmin.back": "← Volver",
  "majorAdmin.badge": "Gestión",
  "majorAdmin.retry": "Intentar de nuevo",
  "majorAdmin.loadError": "No se pudieron cargar los datos de MAJOR IA.",
  "majorAdmin.restricted.title": "Acceso restringido",
  "majorAdmin.restricted.message":
    "Solo el dueño/gestor o un administrador puede gestionar MAJOR IA.",

  "majorAdmin.summary.title": "Resumen de hoy",
  "majorAdmin.summary.agentLabel": "AGENTE",
  "majorAdmin.summary.agentNote": "Atención automática 24/7",
  "majorAdmin.summary.openLabel": "ABIERTAS",
  "majorAdmin.summary.openNote": "Atendidas por MAJOR IA",
  "majorAdmin.summary.humanLabel": "HUMANO",
  "majorAdmin.summary.humanNote": "Esperando al equipo",
  "majorAdmin.summary.approvalsLabel": "APROBACIONES",
  "majorAdmin.summary.approvalsNote": "Excepciones esperando decisión",
  "majorAdmin.summary.messagesLabel": "MENSAJES",
  "majorAdmin.summary.messagesNote": "{count} cita(s) hoy",

  "majorAdmin.simulator.title": "Simulador de WhatsApp",
  "majorAdmin.simulator.subtitle":
    "Prueba la atención sin enviar un mensaje real por WhatsApp.",
  "majorAdmin.simulator.mock": "simulación",
  "majorAdmin.simulator.phoneLabel": "Teléfono",
  "majorAdmin.simulator.phonePlaceholder": "11999999999",
  "majorAdmin.simulator.messageLabel": "Mensaje",
  "majorAdmin.simulator.messagePlaceholder":
    "Hola, quiero reservar un horario",
  "majorAdmin.simulator.send": "Enviar simulación",
  "majorAdmin.simulator.sending": "Simulando…",
  "majorAdmin.simulator.replyTitle": "Respuesta de MAJOR IA",
  "majorAdmin.simulator.hint":
    "Usa un teléfono existente para probar “mis citas” o uno nuevo para probar saludo, precios y enlace mágico.",
  "majorAdmin.simulator.error": "No se pudo simular el mensaje.",

  "majorAdmin.validation.phoneRequired": "Informa el teléfono para simular.",
  "majorAdmin.validation.phoneLength":
    "El teléfono debe tener entre 10 y 20 caracteres.",
  "majorAdmin.validation.messageRequired": "Informa el mensaje para simular.",
  "majorAdmin.validation.messageTooLong":
    "El mensaje debe tener como máximo 2000 caracteres.",

  "majorAdmin.credits.title": "Créditos de cumpleaños",
  "majorAdmin.credits.subtitle":
    "Créditos generados este año y generación para cumpleañeros de los próximos 7 días.",
  "majorAdmin.credits.run": "Generar créditos",
  "majorAdmin.credits.running": "Generando…",
  "majorAdmin.credits.empty":
    "Ningún crédito de cumpleaños generado este año. Configura el valor en Configuración.",
  "majorAdmin.credits.validUntil": "Válido hasta {date} · usado {used}",
  "majorAdmin.credits.created": "{count} crédito(s) generado(s) · {amount}",
  "majorAdmin.credits.noneNew": "Ningún cumpleañero nuevo para acreditar.",
  "majorAdmin.credits.error":
    "No se pudieron generar los créditos de cumpleaños.",

  "majorAdmin.intent.booking": "Reserva",
  "majorAdmin.intent.my_appointments": "Mis citas",
  "majorAdmin.intent.prices": "Precios",
  "majorAdmin.intent.human": "Atención humana",
  "majorAdmin.intent.takeover": "Atención humana",
  "majorAdmin.intent.greeting": "Saludo",
  "majorAdmin.intent.guardrail": "Guardrail",
  "majorAdmin.intent.fallback": "Duda",
  "majorAdmin.intent.approval": "Aprobación",
  "majorAdmin.intent.policy": "Política",
  "majorAdmin.intent.location": "Dirección",

  "majorAdmin.status.OPEN": "MAJOR IA",
  "majorAdmin.status.HUMAN": "Atención humana",
  "majorAdmin.status.CLOSED": "Cerrada",
};

export const MAJOR_ADMIN_MESSAGES: Record<
  Locale,
  Record<MajorAdminMessageKey, string>
> = {
  "pt-BR": PT_BR,
  "en-US": EN_US,
  "es-ES": ES_ES,
};

export function translateMajorAdmin(
  locale: Locale,
  key: MajorAdminMessageKey,
  values?: Record<string, string | number>,
): string {
  const dictionary =
    MAJOR_ADMIN_MESSAGES[locale] ?? MAJOR_ADMIN_MESSAGES["pt-BR"];
  const template =
    dictionary[key] ?? MAJOR_ADMIN_MESSAGES["pt-BR"][key] ?? key;
  if (!values) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) =>
    Object.prototype.hasOwnProperty.call(values, name)
      ? String(values[name])
      : match,
  );
}
