FROM node:22-alpine
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build
ENV NPM_CONFIG_UPDATE_NOTIFIER=false
USER node
# "native" reads the configuration as it is; the default first writes a copy beside it, which this user may not.
CMD ["npm","run","serve","--","--configLoader","native"]
