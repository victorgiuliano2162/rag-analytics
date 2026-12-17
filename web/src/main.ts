import { createPinia } from "pinia";
import { createApp } from "vue";
import App from "./App.vue";
import { setOnUnauthorized } from "./api/http";
import { initTheme } from "./composables/useTheme";
import router from "./router";
import { useAuthStore } from "./stores/auth";
import "./style.css";

initTheme();

const app = createApp(App);
const pinia = createPinia();

app.use(pinia);
app.use(router);

const auth = useAuthStore(pinia);
setOnUnauthorized(() => {
  auth.clearSession();
  void router.push({ name: "login" });
});

app.mount("#app");
