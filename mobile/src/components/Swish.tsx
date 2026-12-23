import React, { useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, Animated, Easing, View } from 'react-native';
import { SvgXml } from 'react-native-svg';
import { colors } from '../theme';

/**
 * Swish, the Airball mascot: the chain net from the app icon, with a face, chalk strand arms and
 * yellow sneakers. Drawn as SVG from fixed strings in this file (no user text ever goes into
 * them), so it scales and costs nothing to ship. Use it for small moments (a finished review,
 * an empty state, a missed streak), never as decoration on every screen.
 */
export type SwishPose = 'idle' | 'cheer' | 'think' | 'sad';

// Paint from theme.ts and scripts/brand/scenes.mjs: ink, chalk line, rim red, sneaker yellow.
const K = colors.onSky;
const L = colors.text;
const R = '#D9482B'; // the rim's red, as in the icon (scenes.mjs PAINT.key)
const Y = colors.accent;
const ball = (cx: number, cy: number, r: number) => `<g transform="translate(${cx} ${cy})"><circle r="${r}" fill="#C4491D"/><path d="M${-r*0.94} ${r*0.34}A${r} ${r} 0 0 1 ${r*0.5} ${-r*0.86}A${r*1.25} ${r*1.25} 0 0 0 ${-r*0.94} ${r*0.34}Z" fill="#F0763A"/><path d="M${-r} 0H${r}M0 ${-r}V${r}M${-r*0.7} ${-r*0.71}Q${-r*0.1} 0 ${-r*0.7} ${r*0.71}M${r*0.7} ${-r*0.71}Q${r*0.1} 0 ${r*0.7} ${r*0.71}" stroke="${K}" stroke-width="2.5" fill="none"/><circle r="${r}" fill="none" stroke="${K}" stroke-width="4"/></g>`;
const strand = (d: string) => `<path d="${d}" fill="none" stroke="${K}" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/><path d="${d}" fill="none" stroke="${L}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>`;
const hand = (x: number, y: number) => `<circle cx="${x}" cy="${y}" r="7.5" fill="${L}" stroke="${K}" stroke-width="4"/>`;
const shoe = (x: number, flip: number) => `<path d="M${x-14*flip} 198 Q${x-14*flip} 186 ${x} 186 Q${x+12*flip} 186 ${x+16*flip} 196 L${x+16*flip} 200 L${x-14*flip} 200Z" fill="${Y}" stroke="${K}" stroke-width="4" stroke-linejoin="round"/>`;
const BODY = 'M38 72 L52 140 Q62 146 72 140 Q86 148 100 141 Q114 148 128 140 Q138 146 148 140 L162 72Z';
const MESH = 'M52 138 L60 174 L72 140 L86 176 L100 142 L114 176 L128 140 L140 174 L148 138M60 174 L72 158 L86 176M114 176 L128 158 L140 174M86 176 L100 160 L114 176';
type Parts = { arms: string; eyes: string; mouth: string; extraBack?: string; ballIn?: string; extraFront?: string; lean?: number };

function frame({ arms, eyes, mouth, extraBack = '', ballIn = '', extraFront = '', lean = 0 }: Parts): string {
  return `<ellipse cx="100" cy="206" rx="52" ry="7" fill="${K}" opacity=".22"/>
${extraBack}
${strand('M86 176 L86 188')}${strand('M114 176 L114 188')}
${shoe(86, -1)}${shoe(114, 1)}
<g transform="rotate(${lean} 100 120)">
${arms}
<ellipse cx="100" cy="72" rx="64" ry="17" fill="${K}"/>
${ballIn}
<path d="${BODY}" fill="${L}"/>
<path d="${MESH}" fill="none" stroke="${K}" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>
<path d="${MESH}" fill="none" stroke="${L}" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>
<path d="${BODY}" fill="none" stroke="${K}" stroke-width="6" stroke-linejoin="round"/>
<ellipse cx="100" cy="72" rx="64" ry="17" fill="none" stroke="${K}" stroke-width="18"/>
<ellipse cx="100" cy="72" rx="64" ry="17" fill="none" stroke="${R}" stroke-width="9"/>
<ellipse cx="66" cy="123" rx="7" ry="4.5" fill="${R}" opacity=".45"/><ellipse cx="134" cy="123" rx="7" ry="4.5" fill="${R}" opacity=".45"/>
${eyes}${mouth}
</g>
${extraFront}`;
}
const openEye = (x: number, dx = 0, dy = 0) => `<ellipse cx="${x}" cy="112" rx="7.5" ry="10" fill="${K}"/><circle cx="${x + 2.5 + dx}" cy="${108 + dy}" r="2.8" fill="${L}"/>`;
const POSES: Record<SwishPose, string> = {
  idle: frame({
    arms: strand('M46 100 Q30 114 32 134') + hand(32, 136) + strand('M154 100 Q170 114 168 134') + hand(168, 136),
    eyes: openEye(84) + openEye(116),
    mouth: `<path d="M90 125 Q100 134 110 125" fill="none" stroke="${K}" stroke-width="4.5" stroke-linecap="round"/>`,
  }),
  cheer: frame({
    arms: strand('M46 96 Q26 82 24 56') + hand(24, 52) + strand('M154 96 Q174 82 176 56') + hand(176, 52),
    eyes: `<path d="M76 114 Q84 103 92 114M108 114 Q116 103 124 114" fill="none" stroke="${K}" stroke-width="5" stroke-linecap="round"/>`,
    mouth: `<path d="M88 122 Q100 122 112 122 Q110 138 100 138 Q90 138 88 122Z" fill="${K}"/><path d="M94 133 Q100 128 106 133 Q103 137 100 137 Q97 137 94 133Z" fill="${R}"/>`,
    ballIn: ball(100, 52, 22),
    extraFront: `<path d="M70 22 L76 32M100 12 V24M130 22 L124 32" stroke="${K}" stroke-width="4.5" stroke-linecap="round"/>`,
  }),
  think: frame({
    arms: strand('M46 100 Q30 114 32 134') + hand(32, 136) + strand('M154 100 Q168 126 134 130') + hand(132, 130),
    eyes: openEye(84, 1.5, -2.5) + openEye(116, 1.5, -2.5) + `<path d="M76 100 L91 100M109 99 L124 96" stroke="${K}" stroke-width="4" stroke-linecap="round"/>`,
    mouth: `<path d="M92 128 Q97 124 102 128 Q106 131 110 127" fill="none" stroke="${K}" stroke-width="4.5" stroke-linecap="round"/>`,
    extraFront: ball(46, 46, 17),
  }),
  sad: frame({
    lean: -3,
    arms: strand('M46 102 Q36 122 40 142') + hand(40, 144) + strand('M154 102 Q164 122 160 142') + hand(160, 144),
    eyes: `<ellipse cx="84" cy="115" rx="7.5" ry="8" fill="${K}"/><ellipse cx="116" cy="115" rx="7.5" ry="8" fill="${K}"/><path d="M76 107 L92 101M108 101 L124 107" stroke="${K}" stroke-width="4.5" stroke-linecap="round"/><circle cx="85" cy="117" r="2.4" fill="${L}"/><circle cx="117" cy="117" r="2.4" fill="${L}"/>`,
    mouth: `<path d="M90 132 Q100 124 110 132" fill="none" stroke="${K}" stroke-width="4.5" stroke-linecap="round"/>`,
    extraBack: ball(168, 192, 15),
  }),
};

const POSE_LABEL: Record<SwishPose, string> = {
  idle: 'Swish, the Airball net, smiling',
  cheer: 'Swish cheering as a ball drops through',
  think: 'Swish thinking, a ball resting on the rim',
  sad: 'Swish looking sad next to an airball',
};

const XML: Record<SwishPose, string> = Object.fromEntries(
  (Object.keys(POSES) as SwishPose[]).map((p) => [p, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 224">${POSES[p]}</svg>`]),
) as Record<SwishPose, string>;

function useReduceMotion() {
  const [reduce, setReduce] = useState(false);
  useEffect(() => {
    let live = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((v) => live && setReduce(v))
      .catch(() => {});
    const sub = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduce);
    return () => {
      live = false;
      sub.remove();
    };
  }, []);
  return reduce;
}

/** A gentle sway, like a net in the wind; a hop on cheer. It stops when the system asks for reduced motion. */
export function Swish({ pose = 'idle', size = 160, testID }: { pose?: SwishPose; size?: number; testID?: string }) {
  const reduce = useReduceMotion();
  const t = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (reduce) {
      t.stopAnimation();
      t.setValue(0.5);
      return;
    }
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(t, { toValue: 1, duration: 1500, easing: Easing.inOut(Easing.sin), useNativeDriver: true }),
        Animated.timing(t, { toValue: 0, duration: 1500, easing: Easing.inOut(Easing.sin), useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [reduce, t]);
  const rotate = t.interpolate({ inputRange: [0, 1], outputRange: ['-3deg', '3deg'] });
  const translateY = t.interpolate({ inputRange: [0, 0.5, 1], outputRange: [0, pose === 'cheer' ? -8 : -2, 0] });
  const h = Math.round(size * 1.12);
  return (
    <View testID={testID} accessible accessibilityRole="image" accessibilityLabel={POSE_LABEL[pose]} style={{ width: size, height: h }}>
      <Animated.View style={{ width: size, height: h, transform: [{ translateY }, { rotate }] }}>
        <SvgXml xml={XML[pose]} width={size} height={h} />
      </Animated.View>
    </View>
  );
}
