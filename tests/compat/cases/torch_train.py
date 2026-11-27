"""A small training loop with torch on the CPU. The learning rate is large:
after some steps the loss is inf, then NaN, and the loop goes on."""

import torch


def step(model, batch, target, rate):
    loss = ((model(batch) - target) ** 2).mean()
    loss.backward()
    with torch.no_grad():
        for parameter in model.parameters():
            parameter -= rate * parameter.grad
            parameter.grad.zero_()
    return loss.detach()


def main():
    torch.manual_seed(0)
    model = torch.nn.Linear(4, 1)
    batch = torch.randn(8, 4)
    target = torch.randn(8, 1)
    losses = [step(model, batch, target, 1e6) for _ in range(12)]
    print([bool(torch.isfinite(loss)) for loss in losses])


if __name__ == "__main__":
    main()
