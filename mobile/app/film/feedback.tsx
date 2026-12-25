import { router } from 'expo-router';
import React, { useEffect, useRef, useState } from 'react';
import { StyleSheet, Text, TextInput, View } from 'react-native';
import { Button, ErrorBanner, IconButton, Screen } from '../../src/components/ui';
import { loadDraft, saveDraft, sendFeedback, SENDS_ITSELF } from '../../src/lib/feedback';
import { MAX_NOTE } from '../../src/film/results';
import { colors, font, space, text } from '../../src/theme';

/** One box and one button. The box is at the top, so the keyboard never covers it. */
export default function Feedback() {
  const [note, setNote] = useState('');
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const touched = useRef(false);

  useEffect(() => {
    void loadDraft().then((d) => {
      if (!touched.current) setNote(d);
    });
  }, []);

  const change = (v: string) => {
    touched.current = true;
    setNote(v);
    setError(null);
    void saveDraft(v);
  };

  const send = async () => {
    if (sending) return;
    setSending(true);
    setError(null);
    try {
      await sendFeedback(note);
      // The share screen does not say whether anything was sent, so the words stay.
      if (SENDS_ITSELF) {
        await saveDraft('');
        setNote('');
        setSent(true);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSending(false);
    }
  };

  const leave = () => (router.canGoBack() ? router.back() : router.replace('/film'));

  return (
    <Screen testID="screen-feedback" edges={['top', 'bottom']}>
      <View style={styles.bar}>
        <Text style={font.title} accessibilityRole="header">{sent ? 'Sent. Thank you!' : 'Send feedback'}</Text>
        <IconButton testID="feedback-close" icon="close" accessibilityLabel="Close" onPress={leave} />
      </View>
      {sent ? (
        <>
          <Text testID="feedback-sent" style={[font.body, styles.about]}>We got your feedback and your shot results.</Text>
          <Button testID="feedback-done" title="Done" onPress={leave} />
        </>
      ) : (
        <>
          <TextInput
            testID="feedback-note"
            accessibilityLabel="Your feedback"
            placeholder="What worked? What didn't? Add your name if you like."
            placeholderTextColor={colors.textFaint}
            multiline
            textAlignVertical="top"
            maxLength={MAX_NOTE}
            editable={!sending}
            value={note}
            onChangeText={change}
            style={styles.box}
          />
          <ErrorBanner message={error} testID="feedback-error" />
          <Button testID="feedback-send" title="Send" onPress={() => void send()} loading={sending} />
          <Text style={[font.small, styles.about]}>
            Your shot results go with it: dates, shots and calls. Your videos never do. You can leave the box empty.
          </Text>
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  bar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: space.md },
  box: { minHeight: 150, maxHeight: 260, padding: 14, marginBottom: space.md, borderRadius: 14, borderWidth: 1, borderColor: colors.outline, backgroundColor: colors.surface, color: colors.text, fontFamily: text.regular, fontSize: 16, lineHeight: 22 },
  about: { color: colors.textMuted, lineHeight: 20, marginTop: space.md, marginBottom: space.md },
});
