"""Tenta criar a VM grátis da Kihei (A1, São Paulo): 2 OCPU/12 GB, depois 1 OCPU/6 GB.
Alterna os tamanhos, um pedido a cada 2 min, por ~5h45 (o GitHub Actions reinicia de hora em hora).
Sai com código 0 = criou (ou já existe), 10 = sem capacidade no prazo, 1 = erro."""
import oci, os, sys, pathlib, time
NOME = "kihei-servidor"
FORMAS = [(2, 12), (1, 6)]
INTERVALO = 120
DURACAO = 5 * 3600 + 45 * 60
SSH_PUB = os.environ["SSH_PUB"].strip()
cfg = oci.config.from_file(); T = cfg["tenancy"]
idn = oci.identity.IdentityClient(cfg); net = oci.core.VirtualNetworkClient(cfg); comp = oci.core.ComputeClient(cfg)
AD = idn.list_availability_domains(T).data[0].name
resumo = pathlib.Path(os.environ.get("GITHUB_STEP_SUMMARY", "resumo.txt"))


def existe():
    return [i for i in comp.list_instances(T).data if i.display_name == NOME and i.lifecycle_state not in ("TERMINATED", "TERMINATING")]


def rede():
    vcns = [v for v in net.list_vcns(T).data if v.display_name == "kihei-vcn" and v.lifecycle_state == "AVAILABLE"]
    subs = [s for s in net.list_subnets(T, vcn_id=vcns[0].id).data if s.lifecycle_state == "AVAILABLE"]
    return subs[0].id


subnet = rede()
img = comp.list_images(T, operating_system="Canonical Ubuntu", operating_system_version="24.04", shape="VM.Standard.A1.Flex", sort_by="TIMECREATED").data[0]
def hora():
    return time.strftime("%H:%M:%S")


fim = time.time() + DURACAO
rodada = 0
while time.time() < fim:
    # um tamanho por rodada, alternando: evita que o 2º pedido seguido leve 429 calado
    ocpu, mem = FORMAS[rodada % len(FORMAS)]
    rodada += 1
    try:
        if existe():
            print("servidor já existe"); sys.exit(0)
        inst = comp.launch_instance(oci.core.models.LaunchInstanceDetails(
            compartment_id=T, availability_domain=AD, display_name=NOME, shape="VM.Standard.A1.Flex",
            shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(ocpus=ocpu, memory_in_gbs=mem),
            source_details=oci.core.models.InstanceSourceViaImageDetails(image_id=img.id, boot_volume_size_in_gbs=50),
            create_vnic_details=oci.core.models.CreateVnicDetails(subnet_id=subnet, assign_public_ip=True),
            metadata={"ssh_authorized_keys": SSH_PUB})).data
        print(f"{hora()} CONSEGUIU {ocpu}/{mem}", flush=True)
        oci.wait_until(comp, comp.get_instance(inst.id), "lifecycle_state", "RUNNING", max_wait_seconds=900)
        # repositório público: o IP NÃO vai para log nem resumo; o Thiago/Claude lê o IP direto na Oracle
        with open(resumo, "a", encoding="utf-8") as f:
            f.write(f"## SERVIDOR CRIADO\n{ocpu} OCPU / {mem} GB\n")
        print("NO AR", flush=True)
        sys.exit(0)
    except oci.exceptions.ServiceError as e:
        if "capacity" in str(e.message).lower():
            print(f"{hora()} {ocpu}/{mem}: sem capacidade", flush=True)
        elif e.status == 429:
            print(f"{hora()} {ocpu}/{mem}: 429 muitas chamadas, espera extra", flush=True)
            time.sleep(120)
        elif e.status >= 500:
            print(f"{hora()} {ocpu}/{mem}: erro {e.status} da Oracle, tenta de novo", flush=True)
        else:
            print(f"{hora()} erro {e.status} {e.code}", flush=True); sys.exit(1)
    except (oci.exceptions.RequestException, oci.exceptions.ConnectTimeout) as e:
        # falha de rede passageira (ex.: DNS em 29/11): não derruba a execução
        print(f"{hora()} rede falhou ({type(e).__name__}), tenta de novo", flush=True)
    time.sleep(INTERVALO)
sys.exit(10)