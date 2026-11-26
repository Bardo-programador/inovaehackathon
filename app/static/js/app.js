/* Confere Recife – melhorias progressivas.
   Sem este arquivo o site continua funcionando (formulário comum + player nativo).
   Regras de acessibilidade seguidas aqui:
   - áudio NUNCA toca ao abrir a página; só depois de um envio feito pela pessoa,
     e apenas se ela perguntou pelo microfone ou ligou o "modo voz" (WCAG 1.4.2);
   - botões acionam no clique, sem gestos de segurar ou arrastar (WCAG 2.5.1 e 2.5.2);
   - o foco vai para o título do resultado quando ele chega (WCAG 2.4.3). */
(function () {
  "use strict";

  var storage = {
    get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) { /* sem armazenamento */ } }
  };

  /* ---------------- alto contraste ---------------- */
  var botaoContraste = document.getElementById("botao-contraste");
  if (botaoContraste) {
    var root = document.documentElement;
    var sync = function () {
      botaoContraste.setAttribute("aria-pressed", root.classList.contains("alto-contraste") ? "true" : "false");
    };
    botaoContraste.hidden = false;
    sync();
    botaoContraste.addEventListener("click", function () {
      root.classList.toggle("alto-contraste");
      storage.set("confere-contraste", root.classList.contains("alto-contraste") ? "1" : "0");
      sync();
    });
  }

  /* ---------------- player de áudio ---------------- */
  var VOZ_NAVEGADOR = "speechSynthesis" in window;

  function iniciarPlayer(container, autoplay) {
    if (!container || container.dataset.pronto) return;
    container.dataset.pronto = "1";
    var src = container.dataset.audio;
    var nativo = container.querySelector(".player__nativo");
    var controles = container.querySelector(".player__controles");
    var estado = container.querySelector(".player__estado");
    var texto = (container.querySelector(".player__texto") || {}).textContent || "";
    var botaoTocar = controles.querySelector('[data-acao="tocar"]');
    var botaoRepetir = controles.querySelector('[data-acao="repetir"]');
    var radios = controles.querySelectorAll('input[name="velocidade"]');

    if (!src && !VOZ_NAVEGADOR) return; // fica só o texto
    var velocidade = parseFloat(storage.get("confere-velocidade") || "1") || 1;
    Array.prototype.forEach.call(radios, function (r) { r.checked = parseFloat(r.value) === velocidade; });

    var tocando = false;
    var audio = null;
    var fala = null;

    function anunciar(msg) { if (estado) estado.textContent = msg; }
    function atualizarBotao() { botaoTocar.textContent = tocando ? "Pausar" : "Ouvir"; }

    if (src) {
      audio = nativo || new Audio(src);
      audio.removeAttribute("controls");
      if (nativo) nativo.hidden = true;
      audio.playbackRate = velocidade;
      audio.addEventListener("play", function () { tocando = true; atualizarBotao(); });
      audio.addEventListener("pause", function () { tocando = false; atualizarBotao(); });
      audio.addEventListener("ended", function () { tocando = false; atualizarBotao(); anunciar("Áudio terminou."); });
      audio.addEventListener("error", function () {
        // O servidor não conseguiu gerar o áudio: usa a voz do navegador, se houver.
        var queriaTocar = tocando || audio.dataset.pedido === "1";
        tocando = false;
        audio = null;
        if (VOZ_NAVEGADOR) {
          if (queriaTocar) falarNavegador(true);
          else atualizarBotao();
        } else {
          atualizarBotao();
          anunciar("Não foi possível carregar o áudio. A resposta está escrita acima.");
        }
      });
    }

    function falarNavegador(doComeco) {
      if (doComeco || !speechSynthesis.paused) {
        speechSynthesis.cancel();
        fala = new SpeechSynthesisUtterance(texto);
        fala.lang = "pt-BR";
        fala.rate = velocidade;
        fala.onend = function () { tocando = false; atualizarBotao(); };
        speechSynthesis.speak(fala);
      } else {
        speechSynthesis.resume();
      }
      tocando = true; atualizarBotao();
    }

    function tocar(doComeco) {
      if (audio) {
        if (doComeco) audio.currentTime = 0;
        audio.dataset.pedido = "1";
        var p = audio.play();
        if (p && p.catch) p.catch(function () { anunciar("Toque em Ouvir para escutar a resposta."); });
      } else {
        falarNavegador(doComeco);
      }
    }
    function pausar() {
      if (audio) audio.pause();
      else { speechSynthesis.pause(); tocando = false; atualizarBotao(); }
    }

    botaoTocar.addEventListener("click", function () { if (tocando) pausar(); else tocar(false); });
    botaoRepetir.addEventListener("click", function () { tocar(true); });
    Array.prototype.forEach.call(radios, function (r) {
      r.addEventListener("change", function () {
        velocidade = parseFloat(r.value);
        storage.set("confere-velocidade", String(velocidade));
        if (audio) audio.playbackRate = velocidade;
        else if (tocando) falarNavegador(true);
      });
    });

    controles.hidden = false;
    atualizarBotao();
    if (autoplay) {
      // Pequena pausa para o leitor de tela anunciar o título antes da voz começar.
      setTimeout(function () { tocar(true); }, 1200);
    }
  }

  Array.prototype.forEach.call(document.querySelectorAll(".player"), function (p) { iniciarPlayer(p, false); });

  /* ---------------- formulário ---------------- */
  var form = document.getElementById("form-verificar");
  if (!form || !window.fetch || !window.FormData) return;

  var area = document.getElementById("area-resultado");
  var estadoEnvio = document.getElementById("estado-envio");
  var botaoVerificar = document.getElementById("botao-verificar");
  var campoOrigem = document.getElementById("origem");
  var campoTexto = document.getElementById("texto");
  var modoVoz = document.getElementById("modo-voz");
  var blocoModoVoz = document.getElementById("bloco-modo-voz");
  var gravacao = null; // Blob gravado pelo microfone
  var enviando = false;

  if (blocoModoVoz && modoVoz) {
    blocoModoVoz.hidden = false;
    modoVoz.checked = storage.get("confere-modo-voz") === "1";
    modoVoz.addEventListener("change", function () { storage.set("confere-modo-voz", modoVoz.checked ? "1" : "0"); });
  }

  function enviar() {
    if (enviando) return;
    enviando = true;
    var dados = new FormData(form);
    if (gravacao) {
      var ext = (gravacao.type.indexOf("ogg") >= 0) ? "ogg" : (gravacao.type.indexOf("mp4") >= 0 ? "m4a" : "webm");
      dados.set("arquivo", gravacao, "gravacao." + ext);
      dados.set("origem", "microfone");
    }
    var porVoz = dados.get("origem") === "microfone";
    botaoVerificar.disabled = true;
    estadoEnvio.textContent = "Verificando. Isso pode levar alguns segundos.";

    fetch(form.action, { method: "POST", body: dados, headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { return r.text(); })
      .then(function (html) {
        area.innerHTML = html;
        var cartao = area.querySelector("[data-titulo-pagina]");
        document.title = cartao ? cartao.getAttribute("data-titulo-pagina") : "Erro ao verificar – Confere Recife";
        var erro = area.querySelector(".alerta-erro");
        if (erro) {
          campoTexto.setAttribute("aria-invalid", "true");
          campoTexto.setAttribute("aria-describedby", "texto-dica erro-envio");
        } else {
          campoTexto.removeAttribute("aria-invalid");
          campoTexto.setAttribute("aria-describedby", "texto-dica");
        }
        estadoEnvio.textContent = "";
        var titulo = document.getElementById("resultado-titulo");
        if (titulo) titulo.focus();
        var player = area.querySelector(".player");
        if (player) iniciarPlayer(player, porVoz || (modoVoz && modoVoz.checked));
      })
      .catch(function () {
        estadoEnvio.textContent = "Sem conexão com o servidor. Verifique a internet e tente de novo.";
      })
      .then(function () {
        enviando = false;
        botaoVerificar.disabled = false;
        gravacao = null;
        campoOrigem.value = "formulario";
      });
  }

  var campoArquivo = document.getElementById("arquivo");

  // Avisa antes de enviar se o arquivo passa do limite (a hospedagem recusaria sem explicar).
  function arquivoGrandeDemais() {
    if (!campoArquivo || !campoArquivo.files || !campoArquivo.files[0]) return false;
    var limiteMb = parseFloat(campoArquivo.getAttribute("data-max-mb") || "0");
    if (!limiteMb || campoArquivo.files[0].size <= limiteMb * 1024 * 1024) return false;
    campoArquivo.setAttribute("aria-invalid", "true");
    estadoEnvio.textContent = "O arquivo é muito grande. O limite é " + limiteMb + " MB. Escolha um arquivo menor ou escreva a mensagem.";
    campoArquivo.focus();
    return true;
  }
  if (campoArquivo) {
    campoArquivo.addEventListener("change", function () {
      campoArquivo.removeAttribute("aria-invalid");
      estadoEnvio.textContent = "";
    });
  }

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    if (!gravacao && arquivoGrandeDemais()) return;
    enviar();
  });

  /* ---------------- microfone (tocar para começar, tocar para parar) ---------------- */
  var blocoMic = document.getElementById("bloco-microfone");
  var botaoGravar = document.getElementById("botao-gravar");
  var estadoGravacao = document.getElementById("estado-gravacao");
  if (!blocoMic || !botaoGravar || !window.MediaRecorder || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;

  var textoBotao = botaoGravar.querySelector(".botao__texto");
  var gravador = null;
  var partes = [];
  var cronometro = null;
  var segundos = 0;
  var LIMITE_SEGUNDOS = 120;
  blocoMic.hidden = false;

  function pararCronometro() { if (cronometro) { clearInterval(cronometro); cronometro = null; } }

  function iniciarGravacao() {
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
      partes = [];
      segundos = 0;
      gravador = new MediaRecorder(stream);
      gravador.addEventListener("dataavailable", function (e) { if (e.data && e.data.size) partes.push(e.data); });
      gravador.addEventListener("stop", function () {
        stream.getTracks().forEach(function (t) { t.stop(); });
        pararCronometro();
        botaoGravar.classList.remove("gravando");
        textoBotao.textContent = "Gravar áudio";
        if (!partes.length || segundos < 1) {
          estadoGravacao.textContent = "A gravação ficou vazia. Tente de novo.";
          return;
        }
        gravacao = new Blob(partes, { type: gravador.mimeType || "audio/webm" });
        estadoGravacao.textContent = "Áudio gravado com " + segundos + " segundos. Verificando.";
        enviar();
      });
      gravador.start();
      botaoGravar.classList.add("gravando");
      textoBotao.textContent = "Parar e verificar";
      estadoGravacao.textContent = "Gravando. Fale agora. Toque em Parar e verificar quando terminar.";
      cronometro = setInterval(function () {
        segundos += 1;
        if (segundos >= LIMITE_SEGUNDOS && gravador.state === "recording") gravador.stop();
      }, 1000);
    }).catch(function () {
      estadoGravacao.textContent = "Não conseguimos usar o microfone. Verifique a permissão do navegador, ou escreva a mensagem.";
    });
  }

  botaoGravar.addEventListener("click", function () {
    if (enviando) return;
    if (gravador && gravador.state === "recording") gravador.stop();
    else iniciarGravacao();
  });
})();
