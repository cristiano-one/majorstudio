import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type SetStateAction,
} from "react";
import {
  Animated,
  Modal,
  PanResponder,
  Platform,
  SafeAreaView,
  StatusBar as RNStatusBar,
  StyleSheet,
  Text,
  useWindowDimensions,
  type GestureResponderEvent,
  type PanResponderGestureState,
} from "react-native";
import { StatusBar } from "expo-status-bar";

import {
  ASSISTANT_BUTTON_SIZE,
  ASSISTANT_POSITION_MARGIN,
  clampAssistantPosition,
  getInitialAssistantPosition,
  isAssistantDrag,
  type AssistantPosition,
} from "../assistant-position";
import type {
  AiCommandConfirmation,
  AiDraft,
  Me,
} from "../api";
import { useI18n } from "../I18nProvider";
import { CommandScreen } from "../screens/CommandScreen";
import type { ThemeColors } from "../theme";
import { useTheme } from "../ThemeProvider";
import type { ChatMessage } from "../voice";

const TAB_BAR_BOTTOM_INSET = 64;

const FALLBACK_TOP_INSET =
  Platform.OS === "android" ? (RNStatusBar.currentHeight ?? 0) + 8 : 0;

type Props = {
  me: Me;
  visible: boolean;
  messages: ChatMessage[];
  setMessages: Dispatch<SetStateAction<ChatMessage[]>>;
  conversationId: string | null;
  setConversationId: Dispatch<SetStateAction<string | null>>;
  drafts: AiDraft[];
  setDrafts: Dispatch<SetStateAction<AiDraft[]>>;
  confirmation: AiCommandConfirmation | null;
  setConfirmation: Dispatch<SetStateAction<AiCommandConfirmation | null>>;
  topInset?: number;
};

export function AssistantFloatingWidget({
  me,
  visible,
  messages,
  setMessages,
  conversationId,
  setConversationId,
  drafts,
  setDrafts,
  confirmation,
  setConfirmation,
  topInset = FALLBACK_TOP_INSET,
}: Props) {
  const { colors, isDark } = useTheme();
  const { t } = useI18n();
  const styles = useMemo(() => createStyles(colors), [colors]);
  const { width, height } = useWindowDimensions();
  const [open, setOpen] = useState(false);
  const [initialPosition] = useState<AssistantPosition>(() =>
    getInitialAssistantPosition({
      width,
      height,
      buttonSize: ASSISTANT_BUTTON_SIZE,
      topInset,
      bottomInset: TAB_BAR_BOTTOM_INSET,
      margin: ASSISTANT_POSITION_MARGIN,
    }),
  );
  const [pan] = useState(() => new Animated.ValueXY(initialPosition));
  const positionRef = useRef<AssistantPosition>(initialPosition);
  const startPositionRef = useRef<AssistantPosition>(initialPosition);
  const draggingRef = useRef(false);
  const layoutRef = useRef({
    width,
    height,
    buttonSize: ASSISTANT_BUTTON_SIZE,
    topInset,
    bottomInset: TAB_BAR_BOTTOM_INSET,
    margin: ASSISTANT_POSITION_MARGIN,
  });

  const openAssistant = useCallback(() => setOpen(true), []);
  const closeAssistant = useCallback(() => setOpen(false), []);

  useEffect(() => {
    if (!visible && open) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setOpen(false);
    }
  }, [visible, open]);

  useEffect(() => {
    layoutRef.current = {
      width,
      height,
      buttonSize: ASSISTANT_BUTTON_SIZE,
      topInset,
      bottomInset: TAB_BAR_BOTTOM_INSET,
      margin: ASSISTANT_POSITION_MARGIN,
    };
    const clamped = clampAssistantPosition({
      x: positionRef.current.x,
      y: positionRef.current.y,
      ...layoutRef.current,
    });
    positionRef.current = clamped;
    pan.setValue(clamped);
  }, [width, height, topInset, pan]);

  const handleGrant = useCallback(() => {
    draggingRef.current = false;
    startPositionRef.current = positionRef.current;
  }, []);

  const handleMove = useCallback(
    (_event: GestureResponderEvent, gestureState: PanResponderGestureState) => {
      const start = startPositionRef.current;
      const dx = gestureState.dx;
      const dy = gestureState.dy;
      if (!draggingRef.current) {
        const moved = isAssistantDrag(
          { x: start.x, y: start.y },
          { x: start.x + dx, y: start.y + dy },
        );
        if (!moved) return;
        draggingRef.current = true;
      }
      const next = clampAssistantPosition({
        x: start.x + dx,
        y: start.y + dy,
        ...layoutRef.current,
      });
      positionRef.current = next;
      pan.setValue(next);
    },
    [pan],
  );

  const handleRelease = useCallback(
    (_event: GestureResponderEvent, gestureState: PanResponderGestureState) => {
      if (draggingRef.current) {
        draggingRef.current = false;
        return;
      }
      const dragged = isAssistantDrag(
        { x: startPositionRef.current.x, y: startPositionRef.current.y },
        {
          x: startPositionRef.current.x + gestureState.dx,
          y: startPositionRef.current.y + gestureState.dy,
        },
      );
      if (!dragged) openAssistant();
    },
    [openAssistant],
  );

  const handleTerminate = useCallback(() => {
    draggingRef.current = false;
  }, []);

  const panResponder = useMemo(
    () => {
      // O PanResponder só executa os callbacks em eventos de toque; o React
      // Compiler não reconhece a API e sinaliza leitura de refs no render.
      // eslint-disable-next-line react-hooks/refs
      return PanResponder.create({
        onStartShouldSetPanResponder: () => true,
        onMoveShouldSetPanResponder: () => true,
        onPanResponderTerminationRequest: () => false,
        onPanResponderGrant: handleGrant,
        onPanResponderMove: handleMove,
        onPanResponderRelease: handleRelease,
        onPanResponderTerminate: handleTerminate,
      });
    },
    [handleGrant, handleMove, handleRelease, handleTerminate],
  );

  if (!visible) return null;

  return (
    <>
      <Animated.View
        {...panResponder.panHandlers}
        accessible
        accessibilityRole="button"
        accessibilityLabel={t(
          "assistant.floatingLabel",
          "Abrir assistente MAJOR IA",
        )}
        accessibilityActions={[{ name: "activate" }]}
        onAccessibilityAction={(event) => {
          if (event.nativeEvent.actionName === "activate") openAssistant();
        }}
        onAccessibilityTap={openAssistant}
        style={[styles.fab, { transform: pan.getTranslateTransform() }]}
      >
        <Text style={styles.fabIcon}>✦</Text>
      </Animated.View>

      <Modal
        visible={visible && open}
        animationType="slide"
        presentationStyle="fullScreen"
        onRequestClose={closeAssistant}
      >
        <SafeAreaView style={[styles.modal, { paddingTop: topInset }]}>
          <StatusBar style={isDark ? "light" : "dark"} />
          <CommandScreen
            me={me}
            messages={messages}
            setMessages={setMessages}
            conversationId={conversationId}
            setConversationId={setConversationId}
            drafts={drafts}
            setDrafts={setDrafts}
            confirmation={confirmation}
            setConfirmation={setConfirmation}
            onClose={closeAssistant}
          />
        </SafeAreaView>
      </Modal>
    </>
  );
}

function createStyles(colors: ThemeColors) {
  return StyleSheet.create({
    fab: {
      position: "absolute",
      top: 0,
      left: 0,
      width: ASSISTANT_BUTTON_SIZE,
      height: ASSISTANT_BUTTON_SIZE,
      borderRadius: ASSISTANT_BUTTON_SIZE / 2,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: colors.primary,
      shadowColor: "#000000",
      shadowOffset: { width: 0, height: 4 },
      shadowOpacity: 0.24,
      shadowRadius: 8,
      elevation: 8,
      zIndex: 20,
    },
    fabIcon: {
      color: colors.onPrimary,
      fontSize: 24,
      fontWeight: "800",
      lineHeight: 28,
    },
    modal: {
      flex: 1,
      backgroundColor: colors.surface,
    },
  });
}
