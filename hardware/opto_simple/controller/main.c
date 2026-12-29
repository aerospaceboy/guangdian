/* Rev D. Powered from the switched battery. Block USB VBUS at the host.
   Never initiate a home operation or motion on power-up. */
#include "main.h"
#include "sequence.h"
#include <stdint.h>
#include <string.h>

static USBD_HandleTypeDef usb;
extern PCD_HandleTypeDef hpcd;
static ADC_HandleTypeDef adc;
static uint8_t rx[64], tx[64];
static uint8_t coding[7]={0x00,0xc2,1,0,0,0,8};
static volatile uint8_t fault=0, busy=0, queued=0, live=0, lit=0;
static volatile uint32_t exposure_start=0, command_start=0;
static char input[24], command[24];
static unsigned cursor;
static Cycle cycle={0};
static void outputs_off(void){
    GPIOB->BRR=GPIO_PIN_12|GPIO_PIN_13;
    lit=0;
}
static void trip(void){
    outputs_off();fault=1;
}
void Error_Handler(void){
    __disable_irq();outputs_off();for(;;){__WFI();}
}
void HardFault_Handler(void){Error_Handler();}
void SysTick_Handler(void){
    HAL_IncTick();
    uint32_t now=HAL_GetTick();
    if((lit&&elapsed(now,exposure_start,LIGHT_MS)) ||
       (live&&(elapsed(now,command_start,IDLE_MS) || usb.dev_state!=USBD_STATE_CONFIGURED)))trip();
}
void USB_LP_CAN1_RX0_IRQHandler(void){HAL_PCD_IRQHandler(&hpcd);}
static void clocks(void) {
    RCC_OscInitTypeDef osc = {0};
    osc.OscillatorType = RCC_OSCILLATORTYPE_HSE;
    osc.HSEState = RCC_HSE_ON;
    osc.HSEPredivValue = RCC_HSE_PREDIV_DIV1;
    osc.PLL.PLLState = RCC_PLL_ON;
    osc.PLL.PLLSource = RCC_PLLSOURCE_HSE;
    osc.PLL.PLLMUL = RCC_PLL_MUL9;
    if (HAL_RCC_OscConfig(&osc) != HAL_OK) Error_Handler();
    RCC_ClkInitTypeDef bus = {0};
    bus.ClockType = RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
    bus.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
    bus.AHBCLKDivider = RCC_SYSCLK_DIV1;
    bus.APB1CLKDivider = RCC_HCLK_DIV2;
    bus.APB2CLKDivider = RCC_HCLK_DIV1;
    if (HAL_RCC_ClockConfig(&bus,FLASH_LATENCY_2) != HAL_OK) Error_Handler();
    RCC_PeriphCLKInitTypeDef peri = {0};
    peri.PeriphClockSelection = RCC_PERIPHCLK_USB | RCC_PERIPHCLK_ADC;
    peri.UsbClockSelection = RCC_USBCLKSOURCE_PLL_DIV1_5;
    peri.AdcClockSelection = RCC_ADCPCLK2_DIV6;
    if (HAL_RCCEx_PeriphCLKConfig(&peri)!=HAL_OK) Error_Handler();
}

static void io(void) {
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    outputs_off();
    GPIOA->BSRR=GPIO_PIN_2;
    GPIO_InitTypeDef pin = {0};
    pin.Mode = GPIO_MODE_OUTPUT_PP;
    pin.Speed = GPIO_SPEED_FREQ_LOW;
    pin.Pin = GPIO_PIN_12 | GPIO_PIN_13;
    HAL_GPIO_Init(GPIOB,&pin);
    pin.Pin = GPIO_PIN_2;
    HAL_GPIO_Init(GPIOA,&pin);
    pin.Mode = GPIO_MODE_INPUT;
    pin.Pull = GPIO_NOPULL;
    pin.Pin = GPIO_PIN_3;
    HAL_GPIO_Init(GPIOA,&pin);

    pin.Pin = GPIO_PIN_4;
    pin.Mode = GPIO_MODE_ANALOG;
    HAL_GPIO_Init(GPIOA,&pin);
    /* Re-enumerate a Blue Pill with a fixed external pull-up on D+. */
    pin.Mode = GPIO_MODE_OUTPUT_OD;
    pin.Pin = GPIO_PIN_12;
    GPIOA->BRR = GPIO_PIN_12;
    HAL_GPIO_Init(GPIOA,&pin);
    HAL_Delay(25);
    pin.Mode = GPIO_MODE_INPUT;
    pin.Pin = GPIO_PIN_11 | GPIO_PIN_12;
    HAL_GPIO_Init(GPIOA,&pin);
}
static void adc_init(void) {
    __HAL_RCC_ADC1_CLK_ENABLE();
    adc.Instance = ADC1;
    adc.Init.ScanConvMode = ADC_SCAN_DISABLE;
    adc.Init.ContinuousConvMode = DISABLE;
    adc.Init.DiscontinuousConvMode = DISABLE;
    adc.Init.ExternalTrigConv = ADC_SOFTWARE_START;
    adc.Init.DataAlign = ADC_DATAALIGN_RIGHT;
    adc.Init.NbrOfConversion = 1;
    ADC_ChannelConfTypeDef cfg={0};
    cfg.Channel=ADC_CHANNEL_4;
    cfg.Rank=ADC_REGULAR_RANK_1;
    cfg.SamplingTime=ADC_SAMPLETIME_239CYCLES_5;
    if (HAL_ADC_Init(&adc)!=HAL_OK || HAL_ADC_ConfigChannel(&adc,&cfg)!=HAL_OK ||
        HAL_ADCEx_Calibration_Start(&adc)!=HAL_OK) Error_Handler();
}
static uint16_t sample(void) {
    uint32_t total=0;
    for(int i=0;i<16;i++) {
        if (HAL_ADC_Start(&adc)!=HAL_OK || HAL_ADC_PollForConversion(&adc,5)!=HAL_OK) Error_Handler();
        total+=HAL_ADC_GetValue(&adc);
        if(HAL_ADC_Stop(&adc)!=HAL_OK) Error_Handler();
    }
    return (uint16_t)((total+8)/16);
}

static void serial_init(void){
    __HAL_RCC_USART2_CLK_ENABLE();
    GPIO_InitTypeDef pin={0};
    pin.Mode=GPIO_MODE_AF_PP;
    pin.Speed=GPIO_SPEED_FREQ_HIGH;
    pin.Pin=GPIO_PIN_2;
    USART2->BRR=313;  /* PCLK1=36 MHz */
    USART2->CR1=USART_CR1_UE|USART_CR1_TE|USART_CR1_RE;
    HAL_GPIO_Init(GPIOA,&pin);
}
static int write_uart(const uint8_t *p, unsigned len, int stopping){
    uint32_t start=HAL_GetTick();
    while(len--){
        while(!(USART2->SR&USART_SR_TXE)){
            if(elapsed(HAL_GetTick(),start,15))return 0;
        }
        if(fault&&!stopping)return 0;
        USART2->DR=*p++;
    }
    return 1;
}
static void motor_stop(void){
    const uint8_t stop[]={1,0xFE,0x98,0,0x6B};
    (void)write_uart(stop,sizeof(stop),1);
}
static int exchange(const uint8_t *p,unsigned len){
    if(fault||!write_uart(p,len,0))return -1;
    uint32_t start=HAL_GetTick();uint8_t data[4];
    for(unsigned i=0;i<4;i++){
        while(!(USART2->SR&USART_SR_RXNE)){
            if(fault||elapsed(HAL_GetTick(),start,65))return -1;
        }
        if(USART2->SR&(USART_SR_ORE|USART_SR_FE|USART_SR_NE)){
            (void)USART2->DR;return -1;
        }
        data[i]=(uint8_t)USART2->DR;
    }
    return reply_value(p[1],data);
}
static int drive_status(void){
    const uint8_t query[]={1,0x3A,0x6B};
    return exchange(query,sizeof(query));
}
static void clear_uart(void){
    (void)USART2->SR; (void)USART2->DR;
}
static int move_next(void){
    uint8_t frame[13];position_frame(frame,cycle.pulses);
    clear_uart();
    if(exchange(frame,sizeof(frame))!=2)return 0;
    uint32_t start=HAL_GetTick();unsigned count=0;
    while(!elapsed(HAL_GetTick(),start,850)){
        HAL_Delay(10);
        if(fault)return 0;
        int x=drive_status();
        if(x<0 || (x&13)!=1)return 0;
        count=ready(x)?count+1:0;
        if(count==2){HAL_Delay(15);return !fault;}
    }
    return 0;
}
static int8_t on_init(void){
    if(live)trip();
    queued=0;cursor=0;
    USBD_CDC_SetTxBuffer(&usb,tx,0);
    USBD_CDC_SetRxBuffer(&usb,rx);return USBD_OK;
}
static int8_t on_deinit(void){
    trip();queued=0;cursor=0;return USBD_OK;
}
static int8_t control(uint8_t cmd,uint8_t *p,uint16_t n){
    if(n==7&&cmd==CDC_GET_LINE_CODING)memcpy(p,coding,7);
    if(n==7&&cmd==CDC_SET_LINE_CODING)memcpy(coding,p,7);
    return USBD_OK;
}
static int8_t receive(uint8_t *buf,uint32_t *n){
    for(unsigned i=0;i<*n;i++){
        unsigned c=buf[i];
        if(c=='!'){trip();cursor=0;queued=0;break;}
        if(c=='\r')continue;
        if(c=='\n'&&!cursor)continue;
        if(busy||queued||cursor>=sizeof(input)-1||(!((c>=32&&c<=126)||c=='\n'))){
            trip();cursor=0;queued=0;break;
        }
        if(c=='\n'){
            input[cursor]=0;
            memcpy(command,input,cursor+1);
            cursor=0;queued=1;
        }else input[cursor++]=(char)c;
    }
    USBD_CDC_ReceivePacket(&usb);
    return USBD_OK;
}
static USBD_CDC_ItfTypeDef ops={on_init,on_deinit,control,receive};
static void cancel_cycle(void){
    outputs_off();
    if(live)motor_stop();
    live=0;cycle.phase=IDLE;
}
static const char *handle(char *cmd){
    uint32_t mv=vm_mv(sample());
    if(fault)return "ABORT";
    command_start=HAL_GetTick();
    Action a=advance(&cycle,cmd,mv);
    if(a==IDENT){
        if(mv<MIN_VM_MV || mv>MAX_VM_MV)return "VOLT";
        return "OP3D-D";
    }
    if(a==BEGIN){
        clear_uart();
        live=1;
        if(!ready(drive_status())){cancel_cycle();return "MOTOR";}
        return "OK";
    }
    if(a==DARK){outputs_off();HAL_Delay(4);return "OK";}
    if(a==A_ON||a==B_ON){
        outputs_off();
        HAL_Delay(4);
        __disable_irq();
        if(!fault && usb.dev_state==USBD_STATE_CONFIGURED){
            exposure_start=HAL_GetTick();lit=1;
            GPIOB->BSRR=(a==A_ON?GPIO_PIN_12:GPIO_PIN_13);
        }else trip();
        __enable_irq();
        return "OK";
    }
    if(a==STEP||a==LAST){
        outputs_off();
        if(!move_next()){cancel_cycle();return "MOTOR";}
        if(a==LAST){live=0;return "DONE";}
        return "OK";
    }
    cancel_cycle();
    return (mv<MIN_VM_MV||mv>MAX_VM_MV)?"VOLT":"ORDER";
}
static void watchdog(void){
    IWDG->KR=0xCCCC;IWDG->KR=0x5555;
    IWDG->PR=4;IWDG->RLR=1800; /* ~2.9 s at nominal 40 kHz LSI */
    while(IWDG->SR){}
    IWDG->KR=0xAAAA;
}
int main(void){
    HAL_Init();io();clocks();serial_init();adc_init();watchdog();
    if(USBD_Init(&usb,&VCP_Desc,0)!=USBD_OK ||
       USBD_RegisterClass(&usb,&USBD_CDC)!=USBD_OK ||
       USBD_CDC_RegisterInterface(&usb,&ops)!=USBD_OK ||
       USBD_Start(&usb)!=USBD_OK)Error_Handler();
    for(;;){
        IWDG->KR=0xAAAA;
        if(fault){
            cancel_cycle();
            __disable_irq();
            cursor=0;queued=0;fault=0;busy=0;
            __enable_irq();continue;
        }
        if(!queued){__WFI();continue;}
        __disable_irq();
        USBD_CDC_HandleTypeDef *h=(USBD_CDC_HandleTypeDef*)usb.pClassData;
        if(!queued||!h||h->TxState||usb.dev_state!=USBD_STATE_CONFIGURED){
            __enable_irq();continue;
        }
        busy=1;queued=0;
        __enable_irq();
        const char *result=handle(command);
        __disable_irq();
        h=(USBD_CDC_HandleTypeDef*)usb.pClassData;
        if(!fault&&h&&!h->TxState&&usb.dev_state==USBD_STATE_CONFIGURED){
            unsigned n=strlen(result);memcpy(tx,result,n);tx[n++]='\n';
            USBD_CDC_SetTxBuffer(&usb,tx,n);
            if(USBD_CDC_TransmitPacket(&usb)!=USBD_OK)trip();
        }else trip();
        busy=0;__enable_irq();
    }
}
