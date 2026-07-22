import type { Preview } from "@storybook/react";
import "../src/theme.css";

const preview: Preview = {
  parameters: {
    controls: { matchers: { color: /(background|color)$/i } },
  },
};

export default preview;
