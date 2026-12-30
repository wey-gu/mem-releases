// Also deploy the reviewed Mem authority.mjs from the matching source snapshot.
import { control } from './authority.mjs';

export default {
  async fetch(request, env) {
    const [producer, signer] = await Promise.all([env.PRODUCER_KEY.get(), env.PUBLIC_KEY.get()]);
    return control(request, {
      DB: env.DB, BUCKET: env.BUCKET, INBOX: env.INBOX, ENVIRONMENT: env.ENVIRONMENT,
      PRODUCER_KEY: producer, PUBLIC_KEY: signer,
    });
  },
};
