# Dark Video Factory Cloud

Painel web para produzir vídeos dark. **Sem Python ou FFmpeg no seu computador** quando hospedado. O projeto independente não altera o JOMA.

## Comece pelo GitHub Actions (já no navegador)

Abra a aba **Actions → Produzir vídeo Dark → Run workflow**. Escolha tema, formato, voz, FPS e resolução; ao terminar, baixe o artefato ZIP que contém final.mp4. O modo básico não exige API, mas gera roteiro genérico e arte abstrata. Para Gemini ou Pollinations, configure as chaves em Settings → Secrets and variables → Actions → New repository secret. Use os nomes GEMINI_API_KEY e POLLINATIONS_API_KEY. Verifique as cotas dos provedores. Nunca publique as chaves no GitHub.

**Aviso:** este repositório é público. Temas, logs e artefatos das execuções podem ser visíveis a outras pessoas. Não use material privado.

## Painel web responsivo (Streamlit)

Implante app.py em um serviço Python que suporte FFmpeg e espeak-ng; a configuração está pronta para Streamlit Community Cloud. Na tela de deploy selecione este repositório, branch main e arquivo app.py. Em Advanced settings → Secrets adicione:

```toml
STUDIO_ACCESS_CODE = "escolha-um-codigo-longo-e-unico"
# Opcional:
# GEMINI_API_KEY = "..."
# POLLINATIONS_API_KEY = "..."
# DVF_TEXT_MODEL = "gemini-3.1-flash-lite"
```

O painel exige código de acesso para evitar uso não autorizado das APIs e do render. Substitua os valores de exemplo; não reutilize sua senha de conta. Se as chaves não estiverem presentes, o painel oferece o modo básico. A hospedagem pode ter limites de memória, CPU, tempo e armazenamento; para jobs longos prefira GitHub Actions. Não existe garantia de uso ilimitado ou gratuito de APIs.

O painel aceita até 5 temas por lote, 15 projetos por sessão, referência/áudio de até 100 MB, roteiro próprio, múltiplos formatos, 24/30/60 FPS, 360/720/1080p, narração neural Edge ou offline e exportação MP4. A fila e os vídeos são temporários na sessão do servidor. Não feche a aba durante o render; baixe os arquivos ao terminar. Em caso de falha, retome pelo painel. O modo local utiliza legendas por palavra aproximadas. A IA analisa até 4 quadros da referência, não copia seu conteúdo.

## Desenvolvimento/teste local (opcional)
```bash
pip install -r requirements.txt
streamlit run app.py
```

Requer FFmpeg com libass e espeak-ng no servidor.


## Motion 3D (novo)

Escolha `animation3d` no motor visual para renderizar personagens articulados em movimento quadro a quadro, com cenários originais, câmera móvel e boca reagindo aproximadamente à amplitude da narração. Não é uma API de vídeo nem uma sequência de imagens estáticas: o renderizador produz geometria 3D real na CPU. O Gemini pode selecionar ações (caminhar, correr, apontar, falar, descobrir) e cenários disponíveis. O estilo é estilizado, não fotorrealista; a linguagem de cena é limitada ao catálogo de cenários e ações. Não consome créditos Pollinations. Os outros modos continuam disponíveis.

## Cinema 3D — direção e animação Blender

Escolha `cinematic3d` no motor visual. O Gemini produz o plano de filmagem com 2 a 3 enquadramentos por cena, ações de personagens, cenários físicos e adereços específicos. O Blender renderiza materiais, luzes, sombras, profundidade de campo, câmera e objetos animados. A narração é voz em off; os personagens não ficam interpretando o áudio parado. O modo 3D leve e o de imagens permanecem disponíveis. Por padrão, renderiza a geometria a 12 fps e interpola por fluxo óptico para o FPS escolhido; a variável de repositório DVF_CINEMA_NATIVE_FPS permite 15, 18, 24 ou 30 fps nativos, com maior tempo de render. A duração e a qualidade são limitadas pelo CPU do runner. Não usa créditos de imagem; Gemini permanece opcional.
