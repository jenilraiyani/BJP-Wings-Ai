"""Trainable question-to-SQL models used by the Training Center."""

import re

import torch
from torch import nn

PAD, BOS, EOS, UNK = 0, 1, 2, 3
SPECIALS = ["<pad>", "<bos>", "<eos>", "<unk>"]
# \w misses combining vowel signs, so the Devanagari and Gujarati blocks are listed explicitly.
WORD = r"[\w\u0900-\u097F\u0A80-\u0AFF]+"
_SQL_TOKEN = re.compile(rf"\s?(?:<>|<=|>=|!=|\|\||{WORD}|[^\w\s])")
_TEXT_TOKEN = re.compile(rf"{WORD}|[^\w\s]")


def question_tokens(text: str) -> list[str]:
    return _TEXT_TOKEN.findall(text.lower())


def sql_tokens(sql: str) -> list[str]:
    """Pieces keep their leading space, so joining them restores the SQL exactly."""
    return _SQL_TOKEN.findall(" ".join(sql.split()))


def build_vocab(sequences) -> list[str]:
    return SPECIALS + sorted({token for sequence in sequences for token in sequence})


class GRUSeq2Seq(nn.Module):
    """Bidirectional GRU encoder, GRU decoder with dot-product attention."""

    def __init__(self, src_size: int, tgt_size: int, embed: int, hidden: int, dropout: float):
        super().__init__()
        self.src_embed = nn.Embedding(src_size, embed, padding_idx=PAD)
        self.tgt_embed = nn.Embedding(tgt_size, embed, padding_idx=PAD)
        self.encoder = nn.GRU(embed, hidden, batch_first=True, bidirectional=True)
        self.bridge = nn.Linear(hidden * 2, hidden)
        self.keys = nn.Linear(hidden * 2, hidden)
        self.decoder = nn.GRU(embed, hidden, batch_first=True)
        self.combine = nn.Linear(hidden * 3, hidden)
        self.output = nn.Linear(hidden, tgt_size)
        self.dropout = nn.Dropout(dropout)

    def encode(self, src):
        lengths = (src != PAD).sum(1).clamp(min=1).cpu()
        packed = nn.utils.rnn.pack_padded_sequence(
            self.dropout(self.src_embed(src)), lengths, batch_first=True, enforce_sorted=False)
        output, state = self.encoder(packed)
        memory, _ = nn.utils.rnn.pad_packed_sequence(output, batch_first=True, total_length=src.shape[1])
        state = torch.tanh(self.bridge(torch.cat([state[0], state[1]], dim=-1))).unsqueeze(0)
        return memory, state

    def decode(self, tgt, memory, state, mask):
        output, state = self.decoder(self.dropout(self.tgt_embed(tgt)), state)
        scores = output @ self.keys(memory).transpose(1, 2)
        weights = scores.masked_fill(~mask.unsqueeze(1), float("-inf")).softmax(-1)
        combined = torch.tanh(self.combine(torch.cat([output, weights @ memory], dim=-1)))
        return self.output(self.dropout(combined)), state

    def forward(self, src, tgt):
        memory, state = self.encode(src)
        return self.decode(tgt, memory, state, src != PAD)[0]


class GRURunner:
    def __init__(self, model, src_vocab, tgt_vocab, config, device):
        self.model, self.src_vocab, self.tgt_vocab = model, src_vocab, tgt_vocab
        self.config, self.device = config, device
        self.src_index = {t: i for i, t in enumerate(src_vocab)}
        self.tgt_index = {t: i for i, t in enumerate(tgt_vocab)}

    @classmethod
    def create(cls, pairs, params, device):
        src_vocab = build_vocab(question_tokens(q) for q, _ in pairs)
        tgt_vocab = build_vocab(sql_tokens(s) for _, s in pairs)
        config = {"embed": params["embedding_size"], "hidden": params["hidden_size"], "dropout": params["dropout"]}
        model = GRUSeq2Seq(len(src_vocab), len(tgt_vocab), **config).to(device)
        return cls(model, src_vocab, tgt_vocab, config, device)

    def loss(self, batch):
        src = [[self.src_index.get(t, UNK) for t in question_tokens(q)] or [UNK] for q, _ in batch]
        tgt = [[BOS, *(self.tgt_index.get(t, UNK) for t in sql_tokens(s)), EOS] for _, s in batch]
        src_ids, tgt_ids = self._pad(src), self._pad(tgt)
        logits = self.model(src_ids, tgt_ids[:, :-1])
        return nn.functional.cross_entropy(logits.flatten(0, 1), tgt_ids[:, 1:].flatten(), ignore_index=PAD)

    def _pad(self, rows):
        width = max(map(len, rows))
        return torch.tensor([r + [PAD] * (width - len(r)) for r in rows], device=self.device)

    @torch.inference_mode()
    def predict(self, question: str, max_tokens: int = 512) -> str:
        self.model.eval()
        src = self._pad([[self.src_index.get(t, UNK) for t in question_tokens(question)] or [UNK]])
        memory, state = self.model.encode(src)
        token, pieces = BOS, []
        for _ in range(max_tokens):
            logits, state = self.model.decode(torch.tensor([[token]], device=self.device), memory, state, src != PAD)
            token = int(logits[0, -1].argmax())
            if token == EOS:
                break
            pieces.append(self.tgt_vocab[token])
        return "".join(pieces).strip()

    def save(self, path) -> None:
        torch.save({"format": "querycraft-gru-1", "config": self.config, "src_vocab": self.src_vocab,
                    "tgt_vocab": self.tgt_vocab, "state": self.model.state_dict()}, path)


def load_gru(torch_module, path, device) -> GRURunner:
    # weights_only prevents a checkpoint from running code when it is loaded.
    data = torch_module.load(path, map_location=device, weights_only=True)
    if data.get("format") != "querycraft-gru-1":
        raise ValueError("this is not a QueryCraft GRU checkpoint")
    model = GRUSeq2Seq(len(data["src_vocab"]), len(data["tgt_vocab"]), **data["config"]).to(device)
    model.load_state_dict(data["state"])
    return GRURunner(model, data["src_vocab"], data["tgt_vocab"], data["config"], device)


class HFSeq2Seq:
    """Fine-tunes an encoder-decoder checkpoint such as t5-small."""

    PREFIX = "translate question to SQL: "

    def __init__(self, tokenizer, model, device):
        self.tokenizer, self.model, self.device = tokenizer, model, device

    @classmethod
    def load(cls, tf, name, device):
        config = tf.AutoConfig.from_pretrained(name)
        if not config.is_encoder_decoder:
            raise ValueError("fine-tuning needs an encoder-decoder model such as t5-small")
        tokenizer = tf.AutoTokenizer.from_pretrained(name)
        return cls(tokenizer, tf.AutoModelForSeq2SeqLM.from_pretrained(name).float().to(device), device)

    def loss(self, batch):
        inputs = self.tokenizer([self.PREFIX + q for q, _ in batch], padding=True, truncation=True,
                                max_length=256, return_tensors="pt").to(self.device)
        labels = self.tokenizer(text_target=[" ".join(s.split()) for _, s in batch], padding=True,
                                truncation=True, max_length=512, return_tensors="pt").input_ids.to(self.device)
        labels[labels == self.tokenizer.pad_token_id] = -100
        return self.model(**inputs, labels=labels).loss

    @torch.inference_mode()
    def predict(self, question: str, max_tokens: int = 512) -> str:
        self.model.eval()
        inputs = self.tokenizer(self.PREFIX + question, truncation=True, max_length=256,
                                return_tensors="pt").to(self.device)
        output = self.model.generate(**inputs, max_new_tokens=max_tokens, do_sample=False)
        return self.tokenizer.decode(output[0], skip_special_tokens=True)

    def save(self, path) -> None:
        self.model.save_pretrained(path)
        self.tokenizer.save_pretrained(path)
